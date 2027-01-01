"""Being a polite visitor: robots.txt, spacing requests per host, waiting when told to slow down, stopping at a bot
check, and the HTTP client every source uses. The client keeps all of these rules itself (_PoliteClient), so a reader
that just calls client().get(...) keeps them too, and it refuses the sites the app never reads (blocked_sites.py).
Its connections go only to public internet addresses (_PublicOnly)."""

import ipaddress
import json
import logging
import re
import socket
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any, Self
from urllib.parse import urljoin, urlsplit

import httpcore
import httpx

from ...clock import retry_after
from ...config import get_settings
from .. import robots as R
from .base import (
    BAD_DATA,
    UA,
    XML_HEADERS,
    BlockedSite,
    BotCheck,
    DiscoveryError,
    PrivateAddress,
    RobotsDisallowed,
    RobotsUnavailable,
    SlowDown,
    _json,
    _ok,
    never_read,
    parse_xml,
)

log = logging.getLogger("uvicorn.error")

transport: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport


def _transport() -> httpx.BaseTransport:
    return transport or _connections()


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


def get_json(url: str, what: str, **kw: Any) -> Any:
    """One GET, answered in JSON. `what` names the source in the error when it isn't."""
    with client() as c:
        return _json(c.get(url, **kw), what)


def get_xml(url: str, what: str) -> ET.Element:
    """One GET, answered with an XML feed."""
    with client() as c:
        return parse_xml(_ok(c.get(url, headers=XML_HEADERS), what).content, what)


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
_holds: dict[str, int] = {}  # queue -> how often a site in it has asked the app to slow down
_limited: dict[str, dict[str, float]] = {}  # Workday data centre -> {site: when it rate-limited the app}
_bot_centres: dict[str, set[str]] = {}  # Workday data centre -> companies that gave a bot check since one last worked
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


# Which sites are being left alone, and until when (time.time()). A site that has said no has said it to all of the app:
# to the server, to check_sources running beside it, and to either after a restart. So the waits are in a file, written
# when one starts and read before a request whenever it has changed. What isn't shared: the pace of requests, and the
# count of Workday companies that gave a bot check (each program needs BOT_CENTRE_LIMIT of its own to leave a whole data
# centre alone, and then the others do too).
WAITS_FILE = get_settings().data_path / "site-waits.json"
_cooldown: dict[str, float] = {}  # after a rate limit: a site, or a Workday data centre
_bot_checked: dict[str, float] = {}  # after a bot check: a site
_bot_centre_until: dict[str, float] = {}  # after bot checks from several of its companies: a Workday data centre
_WAITS = {"cooldown": (_cooldown, COOLDOWN_MAX), "bot_checked": (_bot_checked, BOT_CHECK_WAIT),
          "bot_centre_until": (_bot_centre_until, BOT_CHECK_WAIT)}  # each with the longest one the app would set
_waits_read: dict[Path, tuple[int, int]] = {}  # the file as it was when last read: when it changed, and its size


def _read_waits() -> None:
    """Take in the waits in the file, if it has changed. None that's known already gets shorter, and none is longer than
    the app would make it. Call with _pace_guard held."""
    try:
        about = WAITS_FILE.stat()
        version = (about.st_mtime_ns, about.st_size)
        if _waits_read.get(WAITS_FILE) == version:
            return
        saved = json.loads(WAITS_FILE.read_text(encoding="utf-8"))
        found = {name: {host: float(until) for host, until in saved.get(name, {}).items()} for name in _WAITS}
    except (OSError, *BAD_DATA):
        return  # there is none yet, or it's being written this very moment: the next request looks again
    now = time.time()
    for name, (waits, longest) in _WAITS.items():
        for host, until in found[name].items():
            if until > now:
                waits[host] = max(waits.get(host, 0.0), min(until, now + longest))
    _waits_read[WAITS_FILE] = version


def _save_waits() -> None:
    """Call with _pace_guard held and after _read_waits, since the file is written whole."""
    now = time.time()
    running = {name: {host: until for host, until in waits.items() if until > now} for name, (waits, _) in _WAITS.items()}
    try:
        WAITS_FILE.write_text(json.dumps(running), encoding="utf-8")
    except OSError as e:
        log.warning("Couldn't save which sites are being left alone, so a restart would forget them: %s", e)


def reset_politeness() -> None:
    """Forget what's in memory, as a restart does: robots.txt files, pacing, waits and India filters (tests)."""
    for kept in (_india_facets, _robots, _robots_locks, _next_slot, _holds, _cooldown, _limited, _bot_checked, _bot_centres,
                 _bot_centre_until, _waits_read):
        kept.clear()


def _on(host: str, site: str) -> bool:
    return host == site or host.endswith("." + site)


def _documented_api(host: str, path: str) -> bool:
    return any(_on(host, h) and path.startswith(p) for h, p in DOCUMENTED_APIS)


def workday_centre(host: str) -> str | None:
    """The Workday data centre a company's site runs on (wd5 for adobe.wd5.myworkdayjobs.com)."""
    m = _WD_CENTRE.match(host.lower())
    return m.group(1) if m else None


def _pace_key(host: str) -> tuple[str, float]:
    """Which queue a request waits in, and how far apart its requests go. Queues are per site, except that Workday
    companies on one data centre (wd1, wd5...) share one."""
    host = host.lower()
    if centre := workday_centre(host):
        return centre, max(WORKDAY_INTERVAL, HOST_INTERVALS.get(host, 0.0))
    return host, HOST_INTERVALS.get(host, MIN_INTERVAL)


def _pace(host: str, crawl_delay: float = 0.0) -> None:
    """Wait for the next free slot in this site's queue, so parallel workers never burst requests at it. The answer to
    another request can come in meanwhile: once the site has refused, this one isn't sent, and once it has asked to slow
    down, this one goes to the end of the queue."""
    key, interval = _pace_key(host)
    delay, holds = max(interval, crawl_delay), -1
    while delay > 0 and holds != _holds.get(key, 0):  # the first time, and again if there was one while this waited
        with _pace_guard:
            holds, now = _holds.get(key, 0), time.monotonic()
            slot = max(now, _next_slot.get(key, 0.0))
            _next_slot[key] = slot + delay
        if slot > now:
            time.sleep(slot - now)
        _check_cooldown(host)


def _hold(host: str, seconds: float) -> None:
    """Pause every request to this site (all of a Workday data centre) for a while: it asked to slow down."""
    key = _pace_key(host)[0]
    with _pace_guard:
        _next_slot[key] = max(_next_slot.get(key, 0.0), time.monotonic() + seconds)
        _holds[key] = _holds.get(key, 0) + 1


def _cool_down(host: str, asked: str | None = None) -> None:
    """The site rate-limited the app even after waiting: send it nothing more for a while. When a second company
    on the same Workday data centre does the same, the whole data centre is left alone."""
    host = host.lower()
    centre = workday_centre(host)
    wait = min(max(COOLDOWN, retry_after(asked) or 0.0), COOLDOWN_MAX)
    now = time.time()
    whole = False
    with _pace_guard:
        _read_waits()
        _cooldown[host] = max(_cooldown.get(host, 0.0), now + wait)
        if centre:
            sites = _limited.setdefault(centre, {})
            sites[host] = now
            if sum(1 for t in sites.values() if now - t < COOLDOWN) >= 2:
                _cooldown[centre] = max(_cooldown.get(centre, 0.0), now + wait)
                whole = True
        _save_waits()
    if centre and not whole:
        _hold(host, WORKDAY_PAUSE)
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
    centre = workday_centre(host)
    whole = False
    with _pace_guard:
        _read_waits()
        now = time.time()
        _bot_checked[host] = now + BOT_CHECK_WAIT
        if centre:
            hosts = _bot_centres.setdefault(centre, set())
            hosts.add(host)
            if len(hosts) >= BOT_CENTRE_LIMIT and _bot_centre_until.get(centre, 0.0) <= now:
                _bot_centre_until[centre] = now + BOT_CHECK_WAIT
                whole = True
        _save_waits()
    log.info("%s answered with a bot check; leaving it alone for %.0f hours", host, BOT_CHECK_WAIT / 3600)
    if whole:
        log.info("Workday's %s has now answered with a bot check for %d companies; leaving all of it alone for %.0f "
                 "hours", centre, BOT_CENTRE_LIMIT, BOT_CHECK_WAIT / 3600)


def _bot_check_cleared(host: str) -> None:
    """A Workday company answered normally: its data centre isn't refusing the app, so the count starts again."""
    centre = workday_centre(host)
    if centre:
        with _pace_guard:
            _bot_centres.pop(centre, None)


def _rest(host: str, now: float) -> DiscoveryError | None:
    """Why the app is leaving this site alone right now, if it is: a bot check (the site's own, or its whole Workday
    data centre's) or a cool-down after being rate-limited. Call with _pace_guard held."""
    centre = workday_centre(host)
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
        _read_waits()
        return _rest(host.lower(), time.time()) is not None


def _check_cooldown(host: str) -> None:
    host = host.lower()
    centre = workday_centre(host)
    now = time.time()
    with _pace_guard:
        _read_waits()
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
            _pace(at)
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


def _polite(request: httpx.Request) -> None:
    url = request.url
    host = url.host.lower()
    if never_read(host):
        raise BlockedSite(host)
    _check_cooldown(host)
    crawl_delay = 0.0
    if url.path != "/robots.txt" and not _documented_api(host, url.path):
        rules = robots_rules(host, url.scheme, url.port)
        if not rules.allowed(url.raw_path.decode("ascii", "replace"), ignore_case=workday_centre(host) is not None):
            raise RobotsDisallowed(host)
        crawl_delay = min(rules.crawl_delay or 0.0, MAX_CRAWL_DELAY)
    _pace(host, crawl_delay)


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
        asked = retry_after(r.headers.get("retry-after"))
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

    def connect_tcp(self, host: str, port: int, *args: Any, **kw: Any) -> httpcore.NetworkStream:
        last: Exception | None = None
        for ip in _public_addresses(host):
            try:
                return self._inner.connect_tcp(ip, port, *args, **kw)
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as e:  # try the next address, as the OS would
                last = e
        raise last or httpcore.ConnectError(f"Couldn't connect to {host}.")


class _PublicTransport(httpx.HTTPTransport):
    """httpx's own transport, connecting through _PublicOnly. Every client shares one (_connections), so a server asked
    again soon answers over the connection that's open already: it isn't greeted afresh for each of its 300 boards."""

    def __init__(self) -> None:
        secure = httpx.create_ssl_context(trust_env=False)
        super().__init__(verify=secure, trust_env=False)
        self._pool = httpcore.ConnectionPool(
            ssl_context=secure, network_backend=_PublicOnly(),
            max_connections=100, max_keepalive_connections=20, keepalive_expiry=5.0,  # httpx's own defaults
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        """A client that's done leaves the connections open for the next one. The pool closes them when they've been
        idle for a few seconds."""

    close = __exit__


@lru_cache(maxsize=1)
def _connections() -> _PublicTransport:
    return _PublicTransport()


def check_host(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise DiscoveryError("Only http(s) links can be imported.")
    host = parts.hostname.lower()
    if never_read(host):
        raise BlockedSite(host)
    _public_addresses(host)  # an early, clear answer; every connection checks again (_PublicOnly)
