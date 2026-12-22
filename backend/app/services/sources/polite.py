"""Being a polite visitor: robots.txt, spacing requests per host, waiting when told to slow down, stopping at a bot
check, and the HTTP client every source uses. The client keeps all of these rules itself (_PoliteClient), so a reader
that just calls client().get(...) keeps them too, and it refuses the sites the app never reads (blocked_sites.NO_FETCH).
Its connections go only to public internet addresses (_PublicOnly)."""

import ipaddress
import logging
import re
import socket
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from .. import robots as R
from .base import (
    UA,
    BlockedSite,
    BotCheck,
    DiscoveryError,
    PrivateAddress,
    RobotsDisallowed,
    RobotsUnavailable,
    SlowDown,
    blocked_host,
)

log = logging.getLogger("uvicorn.error")

transport: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport


def _transport() -> httpx.BaseTransport:
    return transport or _public_transport()


# A connection that hasn't opened after 10 seconds almost never does (the site is down, or this network can't reach
# it), and every address the site has gets its own try: waiting 25 seconds each made one dead site cost a check
# nearly a minute. Once connected, a slow answer still gets the full wait.
CONNECT_TIMEOUT = 10.0
READ_TIMEOUT = 25.0
ROBOTS_TIMEOUT = 15.0


def client() -> httpx.Client:
    """The HTTP client for reading any job source. It keeps the rules in _PoliteClient, whichever method you call."""
    return _PoliteClient(
        timeout=httpx.Timeout(READ_TIMEOUT, connect=CONNECT_TIMEOUT),
        transport=_transport(),
        trust_env=False,  # a proxy from the environment would connect for us, around the public-address check
        follow_redirects=False,
        headers={"User-Agent": UA, "Accept": "application/json"},
        event_hooks={"request": [_polite]},
    )


# ------------------------------------------------------------------ politeness: robots.txt and pacing
# Job APIs that hiring platforms document for programs to read (to build careers pages and job boards). The
# robots.txt files on these hosts are written for search engines, so the platforms' API terms apply instead.
# Everything else (Workday and Microsoft careers sites, amazon.jobs, Workable pages, RSS feeds, imported
# links) is read only where the site's robots.txt allows it.
DOCUMENTED_APIS = (
    ("boards-api.greenhouse.io", "/v1/boards/"),
    ("api.lever.co", "/v0/postings/"),
    ("api.eu.lever.co", "/v0/postings/"),
    ("api.ashbyhq.com", "/posting-api/"),
    ("api.smartrecruiters.com", "/v1/companies/"),
    ("api.adzuna.com", "/v1/api/"),
    ("api.openwebninja.com", "/jsearch/"),  # JSearch, with the user's own key
    ("serpapi.com", "/search"),  # SerpApi, with the user's own key
    ("jooble.org", "/api/"),  # and its country sites, e.g. in.jooble.org
    ("himalayas.app", "/jobs/api/"),
    ("hn.algolia.com", "/api/"),
    ("api.apify.com", "/v2/acts/"),  # Apify, with the user's own token
)
# Search APIs that count every request against a plan of yours. Their 429 often means the plan is used up, and asking
# again could cost another search, so they're never asked twice.
METERED = ("api.adzuna.com", "jooble.org", "api.openwebninja.com", "serpapi.com", "api.apify.com")
MIN_INTERVAL = 0.25  # seconds between two requests to the same host
HOST_INTERVALS = {
    "api.lever.co": 1.0, "api.eu.lever.co": 1.0,  # api.lever.co/robots.txt asks for Crawl-delay: 1
    "apply.careers.microsoft.com": 1.5, "careers.qualcomm.com": 1.0,  # refuse quick bursts with 429
}
RETRY_429_DEFAULT = 6.0  # seconds to wait after a 429 that names no Retry-After
RETRY_429_MAX = 30.0  # a longer wait isn't worth holding a check for: the source is retried next time
MAX_CRAWL_DELAY = 10.0
ROBOTS_TTL = 12 * 3600
ROBOTS_RETRY = 600  # after a robots.txt server error
# Every company on Workday's wd5 shares wd5's servers, so requests to all of them share one pace. A 429 from one
# company leaves that company alone for a while and pauses the data centre briefly; once a second company on the
# same data centre says it too, the whole data centre is left alone. (Workday answered 429 at two requests a
# second, so the pace is one a second.)
WORKDAY_INTERVAL = 1.0
WORKDAY_PAUSE = 30.0  # after one company's 429, every request to its data centre waits this long
COOLDOWN = 600.0  # after a site rate-limits the app (and one polite retry didn't help), leave it alone this long
COOLDOWN_MAX = 6 * 3600.0
BOT_CHECK_WAIT = 6 * 3600.0  # a site that answered with a bot check is left alone this long
BOT_CENTRE_LIMIT = 3  # companies on one Workday data centre that answer with a bot check, none succeeding between
# What challenge pages carry: Cloudflare's "Just a moment..." and its challenge scripts, Imperva, PerimeterX, DataDome
REFUSED = (403, 429, 503)  # the answers that can carry a challenge
CHALLENGE_BYTES = 8000  # and how much of one is read to tell
_CHALLENGE = re.compile(r"<title>\s*just a moment|__cf_chl_|challenges\.cloudflare\.com/|cf-chl-widget"
                        r"|_incapsula_resource|px-captcha|captcha-delivery\.com", re.I)
_WD_CENTRE = re.compile(r"^(?:[a-z0-9-]+\.)?(wd\d{1,3})\.myworkday(?:jobs|site)\.com$")

_robots: dict[str, tuple[float, R.Rules | None, int]] = {}  # rules None: robots.txt errored (with that status)
_robots_locks: dict[str, threading.Lock] = {}
_robots_guard = threading.Lock()
_next_slot: dict[str, float] = {}
_cooldown: dict[str, float] = {}  # a site, or a Workday data centre -> until when it's left alone
_limited: dict[str, dict[str, float]] = {}  # Workday data centre -> {site: when it rate-limited the app}
_bot_checked: dict[str, float] = {}  # a site -> until when it's left alone after answering with a bot check
_bot_centres: dict[str, set[str]] = {}  # Workday data centre -> companies that gave a bot check since one last worked
_bot_centre_until: dict[str, float] = {}  # data centre -> until when all of it is left alone for that
_pace_guard = threading.Lock()


# A careers site's India filter (Workday's and Oracle's id for the country) hardly ever changes, so it's kept for a
# few days and the request that looks it up is skipped: one request fewer per company per check.
FACET_TTL = 3 * 86400.0
_india_facets: dict[str, tuple[float, Any]] = {}


def _saved_facet(key: str) -> Any:
    hit = _india_facets.get(key)
    return hit[1] if hit and hit[0] > time.time() else None


def _save_facet(key: str, value: Any) -> None:
    _india_facets[key] = (time.time() + FACET_TTL, value)


def _with_facet(key: str, was_saved: bool, read: Callable[[], int]) -> int:
    """Read a site's jobs with an India filter; returns how many there are. A saved filter that may be out of date
    (the site refused, or it found nothing) is forgotten, so the next check looks it up again."""
    try:
        total = read()
    except DiscoveryError:
        _india_facets.pop(key, None)
        raise
    if was_saved and total == 0:
        _india_facets.pop(key, None)
    return total


def facet_snapshot() -> dict:
    """The India filters still valid, for the check report (so they outlast a restart of the app)."""
    now = time.time()
    return {k: [exp, v] for k, (exp, v) in list(_india_facets.items()) if exp > now}


def load_facets(saved: dict | None) -> None:
    now = time.time()
    for key, item in (saved or {}).items():
        if isinstance(item, list) and len(item) == 2 and isinstance(item[0], (int, float)) and item[0] > now:
            _india_facets.setdefault(key, (float(item[0]), item[1]))


# Waits after a bot check or a rate limit are kept on the monotonic clock, which starts again when the app does, so
# they're saved as wall-clock times (in the check report, like the India filters) and put back by the next check:
# a restart doesn't make the app ask a site again that has just said no. What isn't saved: the short pauses between
# requests, and the count of Workday companies that gave a bot check (it starts again, so a data centre needs
# BOT_CENTRE_LIMIT fresh bot checks to be left alone as a whole; each company's own wait is kept).
_SAVED_WAITS = {"cooldown": _cooldown, "bot_checked": _bot_checked, "bot_centre_until": _bot_centre_until}
_MAX_SAVED_WAITS = 2000


def wait_snapshot() -> dict[str, dict[str, float]]:
    """The waits still running, as wall-clock times, for the check report."""
    mono, wall = time.monotonic(), time.time()
    with _pace_guard:
        return {name: {k: round(wall + (until - mono), 1) for k, until in list(waits.items()) if until > mono}
                for name, waits in _SAVED_WAITS.items()}


def load_waits(saved: dict | None) -> None:
    """Put back the waits an earlier run of the app saved. A wait already running here is never shortened, and
    expired or malformed entries are ignored."""
    if not isinstance(saved, dict):
        return
    mono, wall = time.monotonic(), time.time()
    with _pace_guard:
        for name, waits in _SAVED_WAITS.items():
            items = saved.get(name)
            if not isinstance(items, dict):
                continue
            for host, until in list(items.items())[:_MAX_SAVED_WAITS]:
                if not isinstance(host, str) or not isinstance(until, (int, float)) or isinstance(until, bool):
                    continue
                left = min(until - wall, COOLDOWN_MAX if name == "cooldown" else BOT_CHECK_WAIT)  # never trust more
                if left > 0:
                    waits[host.lower()] = max(waits.get(host.lower(), 0.0), mono + left)


def reset_politeness() -> None:
    """Forget cached robots.txt files, pacing, cool-downs and India filters (tests)."""
    _india_facets.clear()
    with _robots_guard:
        _robots.clear()
        _robots_locks.clear()
    with _pace_guard:
        _next_slot.clear()
        _cooldown.clear()
        _limited.clear()
        _bot_checked.clear()
        _bot_centres.clear()
        _bot_centre_until.clear()


def _on(host: str, site: str) -> bool:
    return host == site or host.endswith("." + site)


def _documented_api(host: str, path: str) -> bool:
    return any(_on(host, h) and path.startswith(p) for h, p in DOCUMENTED_APIS)


def _pace_key(host: str) -> tuple[str, float, str | None]:
    """Which queue a request waits in, how far apart its requests go, and the Workday data centre if any. Queues
    are per site, except that Workday companies on one data centre (wd1, wd5...) share one."""
    host = host.lower()
    if m := _WD_CENTRE.match(host):
        return m.group(1), max(WORKDAY_INTERVAL, HOST_INTERVALS.get(host, 0.0)), m.group(1)
    return host, HOST_INTERVALS.get(host, MIN_INTERVAL), None


def _pace(key: str, delay: float) -> None:
    """Wait for this queue's next free slot, so parallel workers never burst requests at one site."""
    if delay <= 0:
        return
    with _pace_guard:
        now = time.monotonic()
        slot = max(now, _next_slot.get(key, 0.0))
        _next_slot[key] = slot + delay
    if slot > now:
        time.sleep(slot - now)


def _hold(host: str, seconds: float) -> None:
    """Pause every request to this site (all of a Workday data centre) for a while: it asked to slow down."""
    key = _pace_key(host)[0]
    with _pace_guard:
        _next_slot[key] = max(_next_slot.get(key, 0.0), time.monotonic() + seconds)


def _cool_down(host: str, retry_after: str | None = None) -> None:
    """The site rate-limited the app even after waiting: send it nothing more for a while. When a second company
    on the same Workday data centre does the same, the whole data centre is left alone."""
    host = host.lower()
    centre = _pace_key(host)[2]
    wait = min(max(COOLDOWN, _retry_after(retry_after) or 0.0), COOLDOWN_MAX)
    now = time.monotonic()
    whole = False
    with _pace_guard:
        _cooldown[host] = max(_cooldown.get(host, 0.0), now + wait)
        if centre:
            sites = _limited.setdefault(centre, {})
            sites[host] = now
            if sum(1 for t in sites.values() if now - t < COOLDOWN) >= 2:
                _cooldown[centre] = max(_cooldown.get(centre, 0.0), now + wait)
                whole = True
            else:
                _next_slot[centre] = max(_next_slot.get(centre, 0.0), now + WORKDAY_PAUSE)
    log.info("%s rate-limited the app; leaving %s alone for %.0f minutes", host,
             f"all of Workday's {centre}" if whole else "it", wait / 60)


def bot_check(r: httpx.Response) -> bool:
    """A challenge page instead of an answer: a 403, 429 or 503 that Cloudflare marks as a challenge, or an HTML page
    carrying a challenge's script. Not a rate limit: waiting a few seconds doesn't help, and it's about this one site,
    not every company on the same Workday data centre."""
    if r.status_code not in REFUSED:
        return False
    if (r.headers.get("cf-mitigated") or "").lower() == "challenge":
        return True
    if "html" not in (r.headers.get("content-type") or "").lower():
        return False
    try:
        head = r.content[:CHALLENGE_BYTES].decode("utf-8", "replace")
    except httpx.ResponseNotRead:
        return False
    return bool(_CHALLENGE.search(head))


def _bot_checked_by(host: str) -> None:
    """Leave a site that answered with a bot check alone for a few hours. On Workday, one company's bot check says
    nothing about the others (they answer one by one), but when several companies on a data centre have answered
    with one and none has worked in between, the data centre is refusing the app: all of it is left alone too, so
    the app stops asking a site that has said no again and again."""
    host = host.lower()
    centre = _pace_key(host)[2]
    whole = False
    with _pace_guard:
        until = time.monotonic() + BOT_CHECK_WAIT
        _bot_checked[host] = until
        if centre:
            hosts = _bot_centres.setdefault(centre, set())
            hosts.add(host)
            if len(hosts) >= BOT_CENTRE_LIMIT and _bot_centre_until.get(centre, 0.0) <= time.monotonic():
                _bot_centre_until[centre] = until
                whole = True
    log.info("%s answered with a bot check; leaving it alone for %.0f hours", host, BOT_CHECK_WAIT / 3600)
    if whole:
        log.info("Workday's %s has now answered with a bot check for %d companies; leaving all of it alone for %.0f "
                 "hours", centre, BOT_CENTRE_LIMIT, BOT_CHECK_WAIT / 3600)


def _bot_check_cleared(host: str) -> None:
    """A Workday company answered normally: its data centre isn't refusing the app, so the count starts again."""
    centre = _pace_key(host.lower())[2]
    if centre:
        with _pace_guard:
            _bot_centres.pop(centre, None)


def _rest(host: str, now: float) -> DiscoveryError | None:
    """Why the app is leaving this site alone right now, if it is: a bot check (the site's own, or its whole Workday
    data centre's) or a cool-down after being rate-limited. Call with _pace_guard held."""
    centre = _pace_key(host)[2]
    if _bot_checked.get(host, 0.0) > now or (centre and _bot_centre_until.get(centre, 0.0) > now):
        return BotCheck(host)
    if centre and _cooldown.get(centre, 0.0) > now:
        return SlowDown(host, centre)
    if _cooldown.get(host, 0.0) > now:
        return SlowDown(host)
    return None


def resting(host: str) -> bool:
    """Whether a request to this site would be refused before it's sent (see _rest): for callers choosing what to
    ask, so they spend their requests on sites that can answer."""
    with _pace_guard:
        return _rest(host.lower(), time.monotonic()) is not None


def _check_cooldown(host: str) -> None:
    host = host.lower()
    centre = _pace_key(host)[2]
    now = time.monotonic()
    with _pace_guard:
        if centre and centre in _bot_centre_until and _bot_centre_until[centre] <= now:
            del _bot_centre_until[centre]  # the data centre's wait is over: ask again, counting from none
            _bot_centres.pop(centre, None)
        refused = _rest(host, now)
    if refused:
        raise refused


def _fetch_robots(base: str, host: str) -> tuple[R.Rules | None, int]:
    """The site's rules; or None and the status when robots.txt said "not now" (a server error or 429)."""
    url = base + "/robots.txt"
    headers = {"User-Agent": UA, "Accept": "text/plain, */*"}
    with httpx.Client(timeout=httpx.Timeout(ROBOTS_TIMEOUT, connect=CONNECT_TIMEOUT), transport=_transport(),
                      trust_env=False, follow_redirects=False, headers=headers) as c:
        for _ in range(6):  # RFC 9309: follow at least five redirects
            at = urlsplit(url).hostname or host
            _pace(*_pace_key(at)[:2])
            with c.stream("GET", url) as r:
                if r.is_redirect:
                    nxt = urljoin(url, r.headers.get("location", ""))
                    try:
                        check_host(nxt)
                    except DiscoveryError:
                        return R.ALLOW_ALL, r.status_code  # a redirect somewhere we won't go counts as "no robots.txt"
                    url = nxt
                    continue
                if 200 <= r.status_code < 300:
                    body = b""
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) >= R.MAX_BYTES:
                            break
                    return R.parse(body[: R.MAX_BYTES].decode("utf-8", "replace"), UA), r.status_code
                if r.status_code in REFUSED:
                    r.read()
                    if bot_check(r):
                        _bot_checked_by(at)
                        raise BotCheck(at)
                if r.status_code == 429:
                    _cool_down(at, r.headers.get("retry-after"))
                    return None, 429
                if r.status_code >= 500:
                    log.info("robots.txt on %s answered %s", at, r.status_code)
                    return None, r.status_code
                return R.ALLOW_ALL, r.status_code  # 4xx: the site has no robots.txt, so everything is allowed
    return R.ALLOW_ALL, 0


def robots_rules(host: str, scheme: str = "https", port: int | None = None) -> R.Rules:
    """The site's rules for this app (cached). Network errors propagate; a robots.txt server error raises, and so
    does asking a site that rate-limited the app a moment ago."""
    _check_cooldown(host)
    base = f"{scheme}://{host}" + (f":{port}" if port else "")
    with _robots_guard:
        hit = _robots.get(base)
        lock = _robots_locks.setdefault(base, threading.Lock())
    if not (hit and hit[0] > time.monotonic()):
        with lock:  # one fetch per site even when several workers arrive at once
            with _robots_guard:
                hit = _robots.get(base)
            if not (hit and hit[0] > time.monotonic()):
                rules, status = _fetch_robots(base, host)
                hit = (time.monotonic() + (ROBOTS_TTL if rules is not None else ROBOTS_RETRY), rules, status)
                with _robots_guard:
                    _robots[base] = hit
    if hit[1] is None:
        raise RobotsUnavailable(host, hit[2])
    return hit[1]


def _workday_host(host: str) -> bool:
    return bool(_WD_HOST.match(host) or _WD_SITE_HOST.match(host))


def _polite(request: httpx.Request) -> None:
    url = request.url
    host = url.host.lower()
    if blocked_host(host):
        raise BlockedSite(host)
    key, delay, _ = _pace_key(host)
    if url.path != "/robots.txt":
        _check_cooldown(host)
        if not _documented_api(host, url.path):
            rules = robots_rules(host, url.scheme, url.port)
            if not rules.allowed(url.raw_path.decode("ascii", "replace"), ignore_case=_workday_host(host)):
                raise RobotsDisallowed(host)
            if rules.crawl_delay:
                delay = max(delay, min(rules.crawl_delay, MAX_CRAWL_DELAY))
    _pace(key, delay)


def _retry_after(value: str | None) -> float | None:
    """Seconds from a Retry-After header (a number of seconds or an HTTP date); None if absent or unreadable."""
    if not value:
        return None
    v = value.strip()
    if v.isdigit():
        return float(v)
    try:
        when = parsedate_to_datetime(v)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - datetime.now(UTC)).total_seconds())


def _start_of(r: httpx.Response) -> httpx.Response:
    """A streamed answer as a read one, with only the start of its body: enough to tell a challenge from a plain
    refusal. The rest is dropped, because a page behind a pasted link can be any length."""
    head = b""
    for chunk in r.iter_bytes():
        head += chunk
        if len(head) >= CHALLENGE_BYTES:
            break
    r.close()
    as_sent = {"content-encoding", "content-length", "transfer-encoding"}  # about the whole body, still compressed
    headers = [(k, v) for k, v in r.headers.multi_items() if k.lower() not in as_sent]
    return httpx.Response(r.status_code, headers=headers, content=head, request=r.request)


class _PoliteClient(httpx.Client):
    """The client every source uses. Its rules hold whichever method a reader calls, so no reader can forget them.

    Before a request goes out (_polite): blocked sites, sites being left alone, robots.txt, pacing. When the answer
    comes back (here): a bot check raises BotCheck, and the site is left alone for hours. A 429 ("too many requests")
    is waited out, with every other request to that site waiting too, and asked once more. If the site still says no,
    or wants a longer wait than a check can hold for, it's left alone for a while (_cool_down), and the reader gets
    the 429 to report in its own words. METERED search APIs aren't asked again."""

    def send(self, request: httpx.Request, *, stream: bool = False, **kw: Any) -> httpx.Response:
        host = request.url.host.lower()
        r = self._ask(request, host, stream, **kw)
        if r.status_code != 429:
            return r
        asked = _retry_after(r.headers.get("retry-after"))
        wait = RETRY_429_DEFAULT if asked is None else asked
        if wait <= RETRY_429_MAX and not any(_on(host, h) for h in METERED):
            log.info("%s asked to slow down; retrying in %.0fs", host, wait)
            _hold(host, wait)
            time.sleep(wait)
            r = self._ask(request, host, stream, **kw)
            if r.status_code != 429:
                return r
        _cool_down(host, r.headers.get("retry-after"))
        return r

    def _ask(self, request: httpx.Request, host: str, stream: bool, **kw: Any) -> httpx.Response:
        """One request and its answer, unless that is a bot check."""
        r = super().send(request, stream=stream, **kw)
        if stream and r.status_code in REFUSED:
            r = _start_of(r)
        if bot_check(r):
            _bot_checked_by(host)
            raise BotCheck(host)
        if r.status_code == 200:
            _bot_check_cleared(host)
        return r


_WD_HOST = re.compile(r"^[a-z0-9-]+\.wd\d{1,3}\.myworkdayjobs\.com$")
_WD_SITE_HOST = re.compile(r"^wd\d{1,3}\.myworkdaysite\.com$")
# ------------------------------------------------------------------ public addresses only
def _resolve(host: str) -> list[str]:
    return [str(info[4][0]) for info in socket.getaddrinfo(host, None)]


def _public_addresses(host: str) -> list[str]:
    """The host's addresses, if every one is on the public internet. Refuses localhost, private networks
    (Tailscale's included), link-local and cloud metadata addresses."""
    try:
        addrs = _resolve(host)
    except socket.gaierror:
        raise DiscoveryError(f"Couldn't find {host}.") from None
    if not addrs:
        raise DiscoveryError(f"Couldn't find {host}.")
    for a in addrs:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise PrivateAddress()
    return list(dict.fromkeys(addrs))


class _PublicOnly(httpcore.NetworkBackend):
    """Connects to an address it has just checked is public, never to a second answer from DNS.

    Checking a link's host and then letting the HTTP library look it up again would leave a gap: a name can answer
    with a public address to the check and 127.0.0.1 to the connection (DNS rebinding). Here the lookup that is
    checked is the one connected to. TLS and the Host header still use the name, so certificates are verified as
    usual."""

    def __init__(self) -> None:
        self._inner = httpcore.SyncBackend()

    def connect_tcp(self, host: str, port: int, timeout: float | None = None, local_address: str | None = None,
                    socket_options: Any = None) -> httpcore.NetworkStream:
        last: Exception | None = None
        for ip in _public_addresses(host):
            try:
                return self._inner.connect_tcp(ip, port, timeout=timeout, local_address=local_address,
                                               socket_options=socket_options)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:  # try the next address, as the OS would
                last = e
        raise last or httpcore.ConnectError(f"Couldn't connect to {host}.")

    def connect_unix_socket(self, path: str, timeout: float | None = None,
                            socket_options: Any = None) -> httpcore.NetworkStream:
        raise PrivateAddress()

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


class _PublicTransport(httpx.HTTPTransport):
    """httpx's own transport, connecting through _PublicOnly."""

    def __init__(self) -> None:
        super().__init__(trust_env=False)
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False), network_backend=_PublicOnly(),
            max_connections=100, max_keepalive_connections=20, keepalive_expiry=5.0,  # httpx's own defaults
        )


def _public_transport() -> httpx.BaseTransport:
    return _PublicTransport()


# ------------------------------------------------------------------ safe fetching of user-supplied links


def check_host(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise DiscoveryError("Only http(s) links can be imported.")
    host = parts.hostname.lower()
    if blocked_host(host):
        raise BlockedSite(host)
    _public_addresses(host)  # an early, clear answer; every connection checks again (_PublicOnly)


