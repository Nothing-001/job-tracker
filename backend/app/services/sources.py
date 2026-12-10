"""Where openings come from.

* Company career sites, read through the public job-listing APIs that hiring platforms publish for
  careers pages: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Workday, Eightfold (Microsoft)
  and Amazon's own careers site.
* Job-search APIs and feeds: Adzuna, Jooble, Himalayas (remote), the monthly Hacker News
  "Who is hiring?" thread, and any RSS/Atom job feed you add.

Every fetcher returns RawPosting objects; filtering, scoring and storage live in discovery.py.

Never fetched: LinkedIn, Naukri, Indeed and Glassdoor (their terms forbid automated access). Their
job-alert emails reach the app through Gmail sync instead.

Every request goes through `_polite`: pages on careers websites are only read when the site's robots.txt
allows it, and requests to one host are spaced out (honouring Crawl-delay).
"""

import html as htmllib
import ipaddress
import logging
import re
import socket
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx

from ..config import get_settings
from ..textutil import html_to_text, parse_iso, strip_tags
from . import robots as R
from .pay import Pay, make_pay, parse_pay, period_from

log = logging.getLogger("uvicorn.error")

transport: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport
UA = "JobTracker/1.0 (personal job-search tool)"

NO_FETCH = ("linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in")

INDIAN_PLACES = (
    "india", "bangalore", "bengaluru", "hyderabad", "secunderabad", "pune", "mumbai", "navi mumbai", "thane",
    "chennai", "delhi", "new delhi", "noida", "greater noida", "gurgaon", "gurugram", "ghaziabad", "faridabad",
    "ncr", "kolkata", "ahmedabad", "gandhinagar", "jaipur", "chandigarh", "mohali", "panchkula", "kochi", "cochin",
    "indore", "coimbatore", "trivandrum", "thiruvananthapuram", "nagpur", "mysore", "mysuru", "vadodara",
    "bhubaneswar", "lucknow", "visakhapatnam", "vizag", "goa", "surat", "karnataka", "maharashtra", "telangana",
    "tamil nadu", "haryana", "uttar pradesh", "kerala", "gujarat", "west bengal", "rajasthan", "odisha",
    "andhra pradesh",
)
_INDIAN_RX = re.compile(r"\b(?:" + "|".join(re.escape(p) for p in INDIAN_PLACES) + r")\b", re.I)
_IN_CODE = re.compile(r"(?:^|[\s,/(|-])(?:IN|IND)(?=$|[\s,/)|-])")  # "Bengaluru, KA, IN", "IN, KA, Bengaluru"
_US = re.compile(r"\b(?:USA?|United States|Indiana|Indianapolis)\b")  # "IN" is also Indiana's state code


def is_indian(location: str | None) -> bool:
    if not location:
        return False
    return bool(_INDIAN_RX.search(location) or (_IN_CODE.search(location) and not _US.search(location)))


class DiscoveryError(RuntimeError):
    """A source couldn't be read. The message is shown to the user, so it never contains keys or URLs."""


class BoardNotFound(DiscoveryError):
    """The platform has no board under that name (it was renamed, or the company moved elsewhere)."""


class RobotsDisallowed(DiscoveryError):
    """The site's robots.txt asks automated tools not to read this page, so it was left alone."""

    def __init__(self, host: str, label: str | None = None, message: str | None = None):
        self.host = host
        super().__init__(
            message
            or f"{label or host} asks automated tools not to read it (robots.txt), so the app leaves it alone. Create "
            "a job alert on its careers site instead: the alert emails reach the app through Gmail."
        )


class RobotsUnavailable(DiscoveryError):
    """robots.txt answered with a server error or 429: RFC 9309 says to treat the whole site as off-limits for now."""

    def __init__(self, host: str, status: int = 0):
        self.host, self.status = host, status
        why = "asked the app to slow down (HTTP 429)" if status == 429 else (
            f"had a server error (HTTP {status})" if status else "had a server error")
        super().__init__(f"{host} {why}, so it was skipped this time. It's retried on the next check.")


class SlowDown(DiscoveryError):
    """The site (for Workday: the data centre the company's site runs on) rate-limited the app a moment ago, so
    no more requests go there for a while."""

    def __init__(self, host: str, centre: str | None = None):
        self.host = host
        who = f"{host}: Workday's {centre} servers, which also run this site," if centre else host
        super().__init__(f"{who} rate-limited the app a moment ago, so it was skipped this time. "
                         "It's retried on the next check.")


@dataclass
class RawPosting:
    source: str
    title: str
    company: str
    location: str | None = None
    url: str | None = None
    description: str | None = None
    external_id: str | None = None
    posted_at: datetime | None = None
    # True when the source itself restricted results to India (e.g. a Workday country filter), so a
    # vague location like "3 Locations" doesn't get the posting filtered out.
    india_checked: bool = False
    # Pay from the platform's own salary fields; otherwise it's read from the description when stored.
    pay: Pay | None = None
    # Fetches the full description (and exact location) later, only for postings that survive filters.
    details: Callable[[], dict] | None = field(default=None, repr=False, compare=False)


@dataclass
class SearchTerms:
    """What a search-style source should look for, derived from your preferences."""

    queries: list[str]  # role phrases, e.g. ["software engineer", "machine learning engineer"]
    places: list[str]  # city names for sources that search by place; [] means all of India
    india: bool  # every location you listed is in India: ask sources to filter to India
    remote_ok: bool


def client() -> httpx.Client:
    return httpx.Client(
        timeout=25,
        transport=transport,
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
    ("jooble.org", "/api/"),  # and its country sites, e.g. in.jooble.org
    ("himalayas.app", "/jobs/api/"),
    ("hn.algolia.com", "/api/"),
)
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
_WD_CENTRE = re.compile(r"^(?:[a-z0-9-]+\.)?(wd\d{1,3})\.myworkday(?:jobs|site)\.com$")

_robots: dict[str, tuple[float, R.Rules | None, int]] = {}  # rules None: robots.txt errored (with that status)
_robots_locks: dict[str, threading.Lock] = {}
_robots_guard = threading.Lock()
_next_slot: dict[str, float] = {}
_cooldown: dict[str, float] = {}  # a site, or a Workday data centre -> until when it's left alone
_limited: dict[str, dict[str, float]] = {}  # Workday data centre -> {site: when it rate-limited the app}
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


def facet_snapshot() -> dict:
    """The India filters still valid, for the check report (so they outlast a restart of the app)."""
    now = time.time()
    return {k: [exp, v] for k, (exp, v) in list(_india_facets.items()) if exp > now}


def load_facets(saved: dict | None) -> None:
    now = time.time()
    for key, item in (saved or {}).items():
        if isinstance(item, list) and len(item) == 2 and isinstance(item[0], (int, float)) and item[0] > now:
            _india_facets.setdefault(key, (float(item[0]), item[1]))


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


def _documented_api(host: str, path: str) -> bool:
    return any((host == h or host.endswith("." + h)) and path.startswith(p) for h, p in DOCUMENTED_APIS)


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


def _check_cooldown(host: str) -> None:
    host = host.lower()
    centre = _pace_key(host)[2]
    now = time.monotonic()
    with _pace_guard:
        whole = bool(centre) and _cooldown.get(centre or "", 0.0) > now
        site = _cooldown.get(host, 0.0) > now
    if whole:
        raise SlowDown(host, centre)
    if site:
        raise SlowDown(host)


def _fetch_robots(base: str, host: str) -> tuple[R.Rules | None, int]:
    """The site's rules; or None and the status when robots.txt said "not now" (a server error or 429)."""
    url = base + "/robots.txt"
    headers = {"User-Agent": UA, "Accept": "text/plain, */*"}
    with httpx.Client(timeout=15, transport=transport, follow_redirects=False, headers=headers) as c:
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
        when = when.replace(tzinfo=timezone.utc)
    return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())


def _send(c: httpx.Client, method: str, url: str, **kw: Any) -> httpx.Response:
    """One request, retried once after a 429 ("too many requests") when the site asks for a short enough wait.
    While waiting, every other request to that site waits too; if it's still refused, the site is left alone
    for a while (see _cool_down)."""
    r = c.request(method, url, **kw)
    if r.status_code != 429:
        return r
    host = urlsplit(url).hostname or ""
    wait = _retry_after(r.headers.get("retry-after"))
    wait = RETRY_429_DEFAULT if wait is None else wait
    if wait > RETRY_429_MAX:
        _cool_down(host, r.headers.get("retry-after"))
        return r
    log.info("%s asked to slow down; retrying in %.0fs", host, wait)
    _hold(host, wait)
    time.sleep(wait)
    r = c.request(method, url, **kw)
    if r.status_code == 429:
        _cool_down(host, r.headers.get("retry-after"))
    return r


class PartialResults(DiscoveryError):
    """A source stopped part-way (e.g. rate-limited on a later page): keep what it listed before that."""

    def __init__(self, message: str, raws: list["RawPosting"]):
        super().__init__(message)
        self.raws = raws


def _title(slug: str) -> str:
    return re.sub(r"[-_]+", " ", slug).strip().title()


def _json(r: httpx.Response, what: str) -> Any:
    if r.status_code == 404:
        raise BoardNotFound(f"{what}: not found (the link or name may have changed).")
    if r.status_code == 429:
        raise DiscoveryError(f"{what}: rate-limited; it will be retried on the next check.")
    if r.status_code in (401, 403):
        raise DiscoveryError(f"{what}: access refused ({r.status_code}).")
    if r.status_code >= 300:
        raise DiscoveryError(f"{what}: returned {r.status_code}.")
    try:
        return r.json()
    except ValueError:
        raise DiscoveryError(f"{what}: didn't return job data.")


def _text(html: str | None) -> str:
    return html_to_text(html or "")[0] if html and "<" in html else (strip_tags(html) if html else "")


def _epoch(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).replace(tzinfo=None) if value else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _join(parts: Iterable[str | None], sep: str = ", ") -> str:
    return sep.join(dict.fromkeys(p.strip() for p in parts if p and p.strip()))


# ------------------------------------------------------------------ Greenhouse
def fetch_greenhouse(slug: str, company: str | None = None) -> list[RawPosting]:
    base = f"https://boards-api.greenhouse.io/v1/boards/{slug}"
    what = f"Greenhouse board '{slug}'"
    with client() as c:
        if not company:
            info = c.get(base)
            if info.status_code == 404:
                raise BoardNotFound(f"Greenhouse board '{slug}' not found (the company may have moved to another careers site).")
            company = (info.json().get("name") if info.status_code == 200 else None) or _title(slug)
        data = _json(c.get(f"{base}/jobs", params={"content": "true"}), what)
    out = []
    for j in data.get("jobs", []):
        text, _ = html_to_text(htmllib.unescape(j.get("content") or ""))
        out.append(
            RawPosting(
                source=f"greenhouse:{slug}",
                external_id=str(j.get("id")),
                url=j.get("absolute_url"),
                title=j.get("title") or "",
                company=j.get("company_name") or company,
                location=(j.get("location") or {}).get("name"),
                description=text,
                posted_at=parse_iso(j.get("first_published") or j.get("updated_at")),
            )
        )
    return out


# ------------------------------------------------------------------ Lever
def fetch_lever(slug: str, company: str | None = None) -> list[RawPosting]:
    data = None
    with client() as c:
        for host in ("https://api.lever.co", "https://api.eu.lever.co"):
            r = c.get(f"{host}/v0/postings/{slug}", params={"mode": "json"})
            if r.status_code == 200:
                data = r.json()
                break
            if r.status_code != 404:
                raise DiscoveryError(f"Lever site '{slug}' returned {r.status_code}.")
    if data is None:
        raise BoardNotFound(f"Lever site '{slug}' not found (the company may have moved to another careers site).")
    out = []
    for j in data:
        parts = [j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            items, _ = html_to_text(lst.get("content") or "")
            parts.append(f"{lst.get('text', '')}\n{items}")
        parts.append(j.get("additionalPlain") or "")
        cats = j.get("categories") or {}
        loc = _join([cats.get("location"), *(cats.get("allLocations") or [])], "; ")
        if j.get("country") == "IN" and not is_indian(loc):
            loc = _join([loc, "India"])
        if j.get("workplaceType") == "remote" and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        sr = j.get("salaryRange") if isinstance(j.get("salaryRange"), dict) else {}
        pay = make_pay(sr.get("min"), sr.get("max"), sr.get("currency"), period_from(sr.get("interval")) or "year",
                       note="Stated in the posting (salary range)") if sr else None
        out.append(
            RawPosting(
                source=f"lever:{slug}",
                external_id=j.get("id"),
                url=j.get("hostedUrl"),
                title=j.get("text") or "",
                company=company or _title(slug),
                location=loc or None,
                description="\n\n".join(p for p in parts if p.strip()),
                posted_at=parse_iso(j.get("createdAt")),
                pay=pay or parse_pay(j.get("salaryDescriptionPlain"), assume_pay=True),
            )
        )
    return out


# ------------------------------------------------------------------ Ashby
def fetch_ashby(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        data = _json(
            c.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"}),
            f"Ashby board '{slug}'",
        )
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        addr = (j.get("address") or {}).get("postalAddress") or {}
        loc = _join([j.get("location"), *((s or {}).get("location") for s in j.get("secondaryLocations") or [])], "; ")
        country = addr.get("addressCountry")
        if country and country.lower() not in loc.lower():
            loc = _join([loc, country])
        if (j.get("isRemote") or j.get("workplaceType") == "Remote") and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        out.append(
            RawPosting(
                source=f"ashby:{slug}",
                external_id=j.get("id"),
                url=j.get("jobUrl") or j.get("applyUrl"),
                title=j.get("title") or "",
                company=company or _title(slug),
                location=loc or None,
                description=j.get("descriptionPlain") or _text(j.get("descriptionHtml")),
                posted_at=parse_iso(j.get("publishedAt")),
                pay=_ashby_pay(j.get("compensation")),
            )
        )
    return out


def _ashby_pay(comp: Any) -> Pay | None:
    """Ashby's compensation summary: the salary component, else its one-line summary text."""
    if not isinstance(comp, dict):
        return None
    for part in comp.get("summaryComponents") or []:
        if isinstance(part, dict) and "salary" in (part.get("compensationType") or "").lower():
            pay = make_pay(part.get("minValue"), part.get("maxValue"), part.get("currencyCode"),
                           period_from(part.get("interval")) or "year", note="Stated in the posting (compensation)")
            if pay:
                return pay
    return parse_pay(comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary"),
                     assume_pay=True)


# ------------------------------------------------------------------ SmartRecruiters
def fetch_smartrecruiters(cid: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    base = f"https://api.smartrecruiters.com/v1/companies/{cid}/postings"
    what = f"SmartRecruiters '{cid}'"
    india = terms.india if terms else True
    found: dict[str, dict] = {}

    def pages(c: httpx.Client, q: str | None, max_pages: int) -> int:
        total = 0
        for n in range(max_pages):
            params: dict[str, Any] = {"limit": 100, "offset": n * 100}
            if india:
                params["country"] = "in"
            if q:
                params["q"] = q
            data = _json(c.get(base, params=params), what)
            total = int(data.get("totalFound") or 0)
            items = data.get("content") or []
            for p in items:
                if p.get("id"):
                    found.setdefault(str(p["id"]), p)
            if len(items) < 100 or (n + 1) * 100 >= total:
                break
        return total

    with client() as c:
        total = pages(c, None, 3)
        if total > 300 and terms:  # a big employer: search for your roles instead of reading everything
            for q in terms.queries[:4]:
                pages(c, q, 1)

    def details_for(pid: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                d = _json(c.get(f"{base}/{pid}"), what)
            sections = ((d.get("jobAd") or {}).get("sections") or {}).values()
            text = "\n\n".join(_text((s or {}).get("text")) for s in sections if isinstance(s, dict))
            return {"description": text}

        return run

    out = []
    for pid, p in found.items():
        loc = p.get("location") or {}
        country = (loc.get("country") or "").lower()
        where = loc.get("fullLocation") or _join([loc.get("city"), loc.get("region"), "India" if country == "in" else country.upper()])
        if loc.get("remote") and "remote" not in where.lower():
            where = _join([where, "Remote"])
        out.append(
            RawPosting(
                source=f"smartrecruiters:{cid}",
                external_id=pid,
                url=f"https://jobs.smartrecruiters.com/{cid}/{pid}",
                title=p.get("name") or "",
                company=company or (p.get("company") or {}).get("name") or _title(cid),
                location=where or None,
                posted_at=parse_iso(p.get("releasedDate")),
                india_checked=india and country == "in",
                details=details_for(pid),
            )
        )
    return out


# ------------------------------------------------------------------ Workable
def fetch_workable(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        data = _json(
            c.get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", params={"details": "true"}),
            f"Workable account '{slug}'",
        )
    name = company or data.get("name") or _title(slug)
    out = []
    for j in data.get("jobs", []):
        places = [
            _join([l.get("city"), l.get("region"), l.get("country")])
            for l in j.get("locations") or []
            if isinstance(l, dict) and not l.get("hidden")
        ] or [_join([j.get("city"), j.get("state"), j.get("country")])]
        loc = _join(places, "; ")
        if j.get("telecommuting") and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        out.append(
            RawPosting(
                source=f"workable:{slug}",
                external_id=j.get("shortcode") or j.get("code"),
                url=j.get("shortlink") or j.get("url") or j.get("application_url"),
                title=j.get("title") or "",
                company=name,
                location=loc or None,
                description=_text(j.get("description")),
                posted_at=parse_iso(j.get("published_on") or j.get("created_at")),
            )
        )
    return out


# ------------------------------------------------------------------ Workday
_WD_HOST = re.compile(r"^[a-z0-9-]+\.wd\d{1,3}\.myworkdayjobs\.com$")
_WD_SITE_HOST = re.compile(r"^wd\d{1,3}\.myworkdaysite\.com$")
_WD_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


@dataclass(frozen=True)
class WorkdaySite:
    host: str
    tenant: str
    site: str

    @property
    def key(self) -> str:
        if _WD_HOST.match(self.host):
            return f"{self.host.removesuffix('.myworkdayjobs.com')}/{self.site}"
        return f"{self.host}/{self.tenant}/{self.site}"

    @property
    def api(self) -> str:
        return f"https://{self.host}/wday/cxs/{self.tenant}/{self.site}"

    @property
    def careers_url(self) -> str:
        if _WD_HOST.match(self.host):
            return f"https://{self.host}/{self.site}"
        return f"https://{self.host}/recruiting/{self.tenant}/{self.site}"

    @property
    def page_path(self) -> str:
        """The careers site's own path, which Workday robots.txt files allow or disallow per site."""
        return urlsplit(self.careers_url).path.rstrip("/") + "/"

    def job_url(self, external_path: str) -> str:
        return self.careers_url + external_path


def workday_site(key: str) -> WorkdaySite:
    """Accepts 'adobe.wd5/external_experienced', 'adobe.wd5.myworkdayjobs.com/en-US/external_experienced',
    or 'wd3.myworkdaysite.com/recruiting/<tenant>/<site>' (with or without https://)."""
    s = re.sub(r"^https?://", "", key.strip()).split("?")[0].split("#")[0].strip("/")
    host, _, path = s.partition("/")
    host = host.lower()
    if re.fullmatch(r"[a-z0-9-]+\.wd\d{1,3}", host):
        host += ".myworkdayjobs.com"
    parts = [p for p in path.split("/") if p and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}|[a-z]{2}", p)]
    if _WD_HOST.match(host) and parts and _WD_NAME.match(parts[0]):
        return WorkdaySite(host, host.split(".")[0], parts[0])
    if _WD_SITE_HOST.match(host):
        parts = [p for p in parts if p != "recruiting"]
        if len(parts) >= 2 and _WD_NAME.match(parts[0]) and _WD_NAME.match(parts[1]):
            return WorkdaySite(host, parts[0].lower(), parts[1])
    raise ValueError(f"'{key}' isn't a Workday careers link (…myworkdayjobs.com/<site>).")


def _workday_country_facet(facets: list) -> dict[str, list[str]] | None:
    """Find the facet that limits a Workday search to India. Tenants name and nest these differently."""
    exact: list[tuple[int, str, str]] = []
    cities: dict[str, list[str]] = {}

    def walk(param: str, values: list) -> None:
        for v in values or []:
            if not isinstance(v, dict):
                continue
            if isinstance(v.get("values"), list):
                walk(v.get("facetParameter") or param, v["values"])
                continue
            desc, vid = str(v.get("descriptor") or ""), v.get("id")
            if not vid or not desc or not param:
                continue
            if re.fullmatch(r"\s*(?:india|ind)(?:\s*\(in\))?\s*", desc, re.I):
                exact.append((0 if "country" in param.lower() else 1, param, str(vid)))
            elif is_indian(desc):
                cities.setdefault(param, []).append(str(vid))

    for f in facets or []:
        if isinstance(f, dict):
            walk(f.get("facetParameter") or "", f.get("values") or [])
    if exact:
        _, param, vid = min(exact)
        return {param: [vid]}
    if cities:
        param = max(cities, key=lambda k: len(cities[k]))
        return {param: cities[param][:50]}
    return None


def _workday_posted(text: str | None) -> datetime | None:
    s = (text or "").lower()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if "today" in s:
        return now
    if "yesterday" in s:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*days?", s)
    return now - timedelta(days=int(m.group(1))) if m else None


def fetch_workday(key: str, company: str | None = None, terms: SearchTerms | None = None, max_jobs: int = 120) -> list[RawPosting]:
    site = workday_site(key)
    name = company or _title(site.tenant)
    what = f"{name} careers (Workday)"
    india = terms.india if terms else True
    headers = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
    found: dict[str, dict] = {}

    def search(c: httpx.Client, facets: dict, offset: int, text: str = "") -> dict:
        body = {"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": text}
        return _json(_send(c, "POST", f"{site.api}/jobs", json=body, headers=headers), what)

    def collect(c: httpx.Client, facets: dict, text: str, limit: int, first: dict | None = None) -> int:
        first = first or search(c, facets, 0, text)
        total = int(first.get("total") or 0)  # Workday reports the total on the first page only
        batch = first.get("jobPostings") or []
        offset = 0
        while True:
            for p in batch:
                if p.get("externalPath"):
                    found.setdefault(p["externalPath"], p)
            offset += 20
            if not batch or offset >= min(total, limit):
                return total
            batch = search(c, facets, offset, text).get("jobPostings") or []

    # Workday's robots.txt allows or disallows each careers site by its page path (e.g. "Disallow: /HARMAN/");
    # the search API lives under /wday/cxs/, so check the site itself too.
    if not robots_rules(site.host).allowed(site.page_path, ignore_case=True):
        raise RobotsDisallowed(site.host, f"{name}'s careers site")
    with client() as c:
        facets: dict = {}
        checked = False
        text = ""
        first: dict | None = None
        saved = _saved_facet(f"workday:{site.key}") if india else None
        if saved:
            facets, checked = saved, True
        else:
            first = search(c, {}, 0)
            if india:
                facets = _workday_country_facet(first.get("facets") or []) or {}
                checked = bool(facets)
                text = "" if facets else "India"
                if facets:
                    _save_facet(f"workday:{site.key}", facets)
        try:
            total = collect(c, facets, text, max_jobs, first if not (facets or text) else None)
        except DiscoveryError:
            _india_facets.pop(f"workday:{site.key}", None)  # a saved filter may be out of date: look it up next time
            raise
        if saved and total == 0:
            _india_facets.pop(f"workday:{site.key}", None)
        if total > max_jobs and terms:  # a big employer: search for your roles as well
            for q in terms.queries[:4]:
                collect(c, facets, q, 40)

    def details_for(path: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                d = _json(_send(c, "GET", f"{site.api}{path}", headers=headers), what)
            info = d.get("jobPostingInfo") or {}
            loc = _join([info.get("location"), *(info.get("additionalLocations") or [])], "; ")
            country = (info.get("country") or {}).get("descriptor")
            if country and country.lower() not in loc.lower():
                loc = _join([loc, country])
            return {"description": _text(info.get("jobDescription")), "location": loc or None}

        return run

    out = []
    for path, p in found.items():
        loc = p.get("locationsText") or ""
        if re.fullmatch(r"\d+\s+locations?", loc.strip(), re.I):
            loc = ""  # "3 Locations": the details call fills in the real list
        out.append(
            RawPosting(
                source=f"workday:{site.key}"[:60],
                external_id=(p.get("bulletFields") or [None])[0] or path,
                url=site.job_url(path),
                title=p.get("title") or "",
                company=name,
                location=loc or None,
                posted_at=_workday_posted(p.get("postedOn")),
                india_checked=checked,
                details=details_for(path),
            )
        )
    return out


# ------------------------------------------------------------------ Oracle Recruiting Cloud
# Texas Instruments, JPMorgan Chase, Oracle and many others run their careers sites on Oracle's "Candidate
# Experience". Its job list comes from the same public REST API that the careers page itself calls.
_ORACLE_HOST = re.compile(r"^[a-z0-9-]+\.fa(?:\.[a-z0-9-]+)?\.oraclecloud\.com$")
_ORACLE_SITE = re.compile(r"^[A-Za-z0-9_]{1,40}$")
ORACLE_PAGE = 25  # what the careers page itself asks for at a time


@dataclass(frozen=True)
class OracleSite:
    host: str  # e.g. edbz.fa.us2.oraclecloud.com
    site: str  # the site number, e.g. CX or CX_1001

    @property
    def key(self) -> str:
        return f"{self.host}/{self.site}"

    @property
    def api(self) -> str:
        return f"https://{self.host}/hcmRestApi/resources/latest"

    @property
    def careers_url(self) -> str:
        return f"https://{self.host}/hcmUI/CandidateExperience/en/sites/{self.site}/jobs"

    def job_url(self, job_id: str) -> str:
        return f"https://{self.host}/hcmUI/CandidateExperience/en/sites/{self.site}/job/{job_id}"


def oracle_site(key: str) -> OracleSite:
    """Accepts 'edbz.fa.us2.oraclecloud.com/CX' or a Candidate Experience link on an oraclecloud.com address."""
    s = key.strip()
    if re.match(r"^https?://", s, re.I):
        parts = urlsplit(s)
        host = (parts.hostname or "").lower()
        m = re.search(r"/sites/([A-Za-z0-9_]+)", parts.path)
        site = m.group(1) if m else ""
    else:
        host, _, site = s.partition("/")
        host, site = host.lower(), site.strip("/")
    if not _ORACLE_HOST.match(host) or not _ORACLE_SITE.match(site):
        raise ValueError(f"'{key}' isn't an Oracle careers site (like edbz.fa.us2.oraclecloud.com/CX).")
    return OracleSite(host, site)


def _oracle_date(value: str | None) -> datetime | None:
    try:
        return datetime.strptime((value or "")[:10], "%Y-%m-%d") if value else None
    except ValueError:
        return None


def fetch_oracle(key: str, company: str | None = None, terms: SearchTerms | None = None, max_jobs: int = 150) -> list[RawPosting]:
    site = oracle_site(key)
    name = company or _title(site.host.split(".")[0])
    what = f"{name} careers (Oracle)"
    india = terms.india if terms else True
    url = f"{site.api}/recruitingCEJobRequisitions"

    def block(c: httpx.Client, finder: str) -> dict:
        # The finder's ; , = separators go unencoded, exactly as the careers page sends them.
        q = f"onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site.site}{finder}"
        items = _json(_send(c, "GET", f"{url}?{q}"), what).get("items") or []
        return items[0] if items else {}

    found: dict[str, dict] = {}

    def collect(c: httpx.Client, extra: str, limit: int) -> int:
        offset, total = 0, 0
        while offset < limit:
            b = block(c, f"{extra},limit={ORACLE_PAGE},offset={offset},sortBy=POSTING_DATES_DESC")
            batch = b.get("requisitionList") or []
            total = int(b.get("TotalJobsCount") or 0)
            for r in batch:
                if r.get("Id"):
                    found.setdefault(str(r["Id"]), r)
            offset += ORACLE_PAGE
            if not batch or offset >= total:
                break
        return total

    checked = False
    with client() as c:
        extra = ""
        saved = _saved_facet(f"oracle:{site.key}") if india else None
        if saved:
            extra, checked = saved, True
        elif india:
            facets = block(c, ",facetsList=LOCATIONS,limit=1").get("locationsFacet") or []
            country = next((f for f in facets if (f.get("Name") or "").strip().lower() == "india"), None)
            if country is None:
                return []  # nothing open in India on this site
            extra, checked = f",selectedLocationsFacet={country['Id']}", True
            _save_facet(f"oracle:{site.key}", extra)
        try:
            total = collect(c, extra, max_jobs)
        except DiscoveryError:
            _india_facets.pop(f"oracle:{site.key}", None)
            raise
        if saved and total == 0:
            _india_facets.pop(f"oracle:{site.key}", None)
        if total > max_jobs and terms:  # a big employer: search for your roles as well
            for q in terms.queries[:4]:
                kw = re.sub(r"[^A-Za-z0-9+#. -]", " ", q).strip().replace(" ", "%20")
                if kw:
                    collect(c, f"{extra},keyword=%22{kw}%22", ORACLE_PAGE * 2)

    def details_for(job_id: str) -> Callable[[], dict]:
        def run() -> dict:
            q = f"expand=all&onlyData=true&finder=ById;Id=%22{job_id}%22,siteNumber={site.site}"
            with client() as c:
                d = _json(_send(c, "GET", f"{site.api}/recruitingCEJobRequisitionDetails?{q}"), what)
            info = (d.get("items") or [{}])[0]
            parts = (info.get(k) for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr"))
            desc = "\n\n".join(t for t in (_text(p) for p in parts) if t)
            locs = [info.get("PrimaryLocation"), *((x or {}).get("Name") for x in info.get("secondaryLocations") or [])]
            return {"description": desc, "location": _join(locs, "; ") or None}

        return run

    out = []
    for job_id, r in found.items():
        locs = [r.get("PrimaryLocation"), *((x or {}).get("Name") for x in r.get("secondaryLocations") or [])]
        out.append(
            RawPosting(
                source=f"oracle:{site.key}"[:60],
                external_id=job_id,
                url=site.job_url(job_id),
                title=r.get("Title") or "",
                company=name,
                location=_join(locs, "; ") or None,
                posted_at=_oracle_date(r.get("PostedDate")),
                india_checked=checked,
                details=details_for(job_id),
            )
        )
    return out


# ------------------------------------------------------------------ Jibe careers sites (AMD and others)
# Sites built on Jibe serve their job search from /api/jobs on the careers address itself, ten jobs a page, with
# the full description included.
_JIBE_HOST = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")
JIBE_PAGES = 12
# Where each site lists its jobs, when it isn't AMD's /careers-home/jobs.
JIBE_JOBS_PATH = {"careers.se.com": "/jobs"}


def jibe_host(key: str) -> str:
    host = re.sub(r"^https?://", "", key.strip().lower()).split("/")[0]
    if not _JIBE_HOST.match(host):
        raise ValueError(f"'{key}' isn't a careers site address (like careers.amd.com).")
    return host


def _jibe_date(d: dict) -> datetime | None:
    """AMD's site gives ISO dates; Schneider Electric's gives "December 7, 2026"."""
    for key in ("posted_date", "create_date"):
        value = d.get(key)
        got = parse_iso(value)
        if got:
            return got
        if isinstance(value, str):
            try:
                return datetime.strptime(value.strip(), "%B %d, %Y")
            except ValueError:
                pass
    return None


def _jibe_url(host: str, slug: str, d: dict) -> str:
    """The job page: the site's own link when it gives one (Schneider Electric's /jobs/<id>), else AMD's layout."""
    canonical = str(((d.get("meta_data") or {}).get("canonical_url")) or "")
    if canonical.startswith(f"https://{host}/"):
        return canonical
    return f"https://{host}{JIBE_JOBS_PATH.get(host, '/careers-home/jobs')}/{slug}?lang=en-us"


def fetch_jibe(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    host = jibe_host(key)
    name = company or _title(host.split(".")[-2])
    what = f"{name} careers"
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    with client() as c:
        for page in range(1, JIBE_PAGES + 1):
            params: dict[str, Any] = {"page": page, "sortBy": "posted_date", "descending": "true", "internal": "false"}
            if india:
                params["location"] = "India"
            data = _json(_send(c, "GET", f"https://{host}/api/jobs", params=params), what)
            jobs = data.get("jobs") or []
            for j in jobs:
                d = (j or {}).get("data") or {}
                if d.get("slug") or d.get("req_id"):
                    found.setdefault(str(d.get("slug") or d.get("req_id")), d)
            if not jobs or len(found) >= int(data.get("totalCount") or data.get("count") or 0):
                break
    out = []
    for slug, d in found.items():
        loc = d.get("full_location") or _join([d.get("city"), d.get("state"), d.get("country")])
        desc = "\n\n".join(t for t in (_text(d.get(k)) for k in ("description", "responsibilities", "qualifications")) if t)
        out.append(
            RawPosting(
                source=f"jibe:{host}"[:60],
                external_id=str(d.get("req_id") or slug),
                url=_jibe_url(host, slug, d),
                title=d.get("title") or "",
                company=name,
                location=loc or None,
                description=desc or None,
                posted_at=_jibe_date(d),
                india_checked=india and (d.get("country") or "").strip().lower() == "india",
            )
        )
    return out


# ------------------------------------------------------------------ Eightfold (Microsoft's careers site)
EIGHTFOLD_HOSTS = {
    "microsoft.com": "apply.careers.microsoft.com", "qualcomm.com": "careers.qualcomm.com",
    "infineon.com": "jobs.infineon.com", "ericsson.com": "jobs.ericsson.com",
}
_DOMAIN = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def eightfold_host(domain: str) -> str:
    if not _DOMAIN.match(domain):
        raise ValueError(f"'{domain}' isn't a company domain.")
    return EIGHTFOLD_HOSTS.get(domain) or f"{domain.split('.', maxsplit=1)[0]}.eightfold.ai"


def fetch_eightfold(domain: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    host = eightfold_host(domain)
    what = f"{company or _title(domain.split('.', maxsplit=1)[0])} careers"
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    stopped: str | None = None  # why paging stopped early, when it did
    older = False  # the site hasn't switched on the newer search API
    with client() as c:
        for q in (terms.queries[:4] if terms else [""]) or [""]:
            start = 0
            for _ in range(5):
                params: dict[str, Any] = {"domain": domain, "query": q, "start": start}
                if india:
                    params["location"] = "India"
                try:
                    r = _send(c, "GET", f"https://{host}/api/pcsx/search", params=params)
                    if r.status_code == 403 and not found and "not enabled" in r.text.lower():
                        older = True
                        break
                    data = _json(r, what)
                except DiscoveryError as e:
                    if not found:
                        raise
                    stopped = "was rate-limited" if "rate-limited" in str(e) else "stopped answering"
                    break
                d = data.get("data") or {}
                positions = d.get("positions") or []
                for p in positions:
                    if p.get("id"):
                        found.setdefault(str(p["id"]), p)
                start += len(positions)
                if not positions or start >= int(d.get("count") or 0):
                    break
            if stopped or older:
                break
    if older:
        return _fetch_eightfold_v2(host, domain, company, terms)

    def details_for(pid: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                r = _send(c, "GET", f"https://{host}/api/pcsx/position_details",
                          params={"position_id": pid, "domain": domain, "hl": "en"})
            if r.status_code != 200:
                return {}
            d = (r.json() or {}).get("data") or {}
            return {"description": _text(d.get("jobDescription") or d.get("job_description") or "")}

        return run

    out = []
    for pid, p in found.items():
        locs = p.get("locations") or p.get("standardizedLocations") or []
        loc = _join(locs if isinstance(locs, list) else [str(locs)], "; ")
        path = p.get("positionUrl") or f"/careers/job/{pid}"
        out.append(
            RawPosting(
                source=f"eightfold:{domain}",
                external_id=str(p.get("displayJobId") or pid),
                url=f"https://{host}{path}" if path.startswith("/") else path,
                title=p.get("name") or "",
                company=company or _title(domain.split(".", maxsplit=1)[0]),
                location=loc or None,
                posted_at=_epoch(p.get("postedTs") or p.get("creationTs")),
                india_checked=india and is_indian(loc),
                details=details_for(pid),
            )
        )
    if stopped:
        raise PartialResults(
            f"{what}: {stopped} part-way, so this check kept the {len(out)} openings listed before that. The rest are "
            "read on the next check.",
            out,
        )
    return out


EIGHTFOLD_V2_PAGE = 10


def _fetch_eightfold_v2(host: str, domain: str, company: str | None, terms: SearchTerms | None) -> list[RawPosting]:
    """Eightfold careers sites that haven't switched on the newer search API (STMicroelectronics', for one) still
    answer the older one, which the careers page itself uses: 10 openings a page, descriptions fetched one by one."""
    what = f"{company or _title(domain.split('.', maxsplit=1)[0])} careers"
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    stopped: str | None = None
    with client() as c:
        for q in (terms.queries[:4] if terms else [""]) or [""]:
            start = 0
            for _ in range(5):
                params: dict[str, Any] = {"domain": domain, "start": start, "num": EIGHTFOLD_V2_PAGE,
                                          "sort_by": "timestamp"}
                if q:
                    params["query"] = q
                if india:
                    params["location"] = "India"
                try:
                    data = _json(_send(c, "GET", f"https://{host}/api/apply/v2/jobs", params=params), what)
                except DiscoveryError as e:
                    if not found:
                        raise
                    stopped = "was rate-limited" if "rate-limited" in str(e) else "stopped answering"
                    break
                positions = data.get("positions") or []
                for p in positions:
                    if p.get("id"):
                        found.setdefault(str(p["id"]), p)
                start += len(positions)
                if not positions or start >= int(data.get("count") or 0):
                    break
            if stopped:
                break

    def details_for(pid: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                r = _send(c, "GET", f"https://{host}/api/apply/v2/jobs/{pid}", params={"domain": domain})
            if r.status_code != 200:
                return {}
            return {"description": _text((r.json() or {}).get("job_description") or "")}

        return run

    out = []
    for pid, p in found.items():
        locs = p.get("locations") or [p.get("location")]
        loc = _join(locs if isinstance(locs, list) else [str(locs)], "; ")
        url = p.get("canonicalPositionUrl") or ""
        out.append(
            RawPosting(
                source=f"eightfold:{domain}",
                external_id=str(p.get("display_job_id") or pid),
                url=url if url.startswith(f"https://{host}/") else f"https://{host}/careers/job/{pid}",
                title=p.get("name") or p.get("posting_name") or "",
                company=company or _title(domain.split(".", maxsplit=1)[0]),
                location=loc or None,
                posted_at=_epoch(p.get("t_create")),
                india_checked=india and is_indian(loc),
                details=details_for(pid),
            )
        )
    if stopped:
        raise PartialResults(
            f"{what}: {stopped} part-way, so this check kept the {len(out)} openings listed before that. The rest are "
            "read on the next check.",
            out,
        )
    return out


# ------------------------------------------------------------------ Amazon
def fetch_amazon(terms: SearchTerms) -> list[RawPosting]:
    found: dict[str, dict] = {}
    with client() as c:
        for q in terms.queries[:4] or ["software"]:
            params: dict[str, Any] = {"base_query": q, "result_limit": 100, "offset": 0, "sort": "recent"}
            if terms.india:
                params["normalized_country_code[]"] = "IND"
            data = _json(c.get("https://www.amazon.jobs/en/search.json", params=params), "Amazon jobs")
            for j in data.get("jobs") or []:
                found.setdefault(str(j.get("id_icims") or j.get("id")), j)
    out = []
    for jid, j in found.items():
        posted = None
        try:
            posted = datetime.strptime(j.get("posted_date") or "", "%B %d, %Y")
        except ValueError:
            pass
        desc = "\n\n".join(
            _text(j.get(k)) for k in ("description", "basic_qualifications", "preferred_qualifications") if j.get(k)
        )
        out.append(
            RawPosting(
                source="amazon",
                external_id=jid,
                url="https://www.amazon.jobs" + (j.get("job_path") or f"/en/jobs/{jid}"),
                title=j.get("title") or "",
                company="Amazon Web Services (AWS)" if j.get("business_category") == "aws" else "Amazon",
                location=j.get("normalized_location") or j.get("location"),
                description=desc,
                posted_at=posted,
                india_checked=terms.india and j.get("country_code") == "IND",
            )
        )
    return out


# ------------------------------------------------------------------ Adzuna
def fetch_adzuna(terms: SearchTerms) -> list[RawPosting]:
    s = get_settings()
    if not (s.adzuna_app_id and s.adzuna_app_key):
        return []
    out: list[RawPosting] = []
    with client() as c:
        for role in terms.queries[:3]:
            for place in (terms.places or [""])[:2]:  # at most 6 calls per run: well inside the free quota
                params = {
                    "app_id": s.adzuna_app_id,
                    "app_key": s.adzuna_app_key,
                    "what": role,
                    "results_per_page": 30,
                    "max_days_old": 7,
                    "sort_by": "date",
                    "content-type": "application/json",
                }
                if place:
                    params["where"] = place
                r = c.get("https://api.adzuna.com/v1/api/jobs/in/search/1", params=params)
                if r.status_code in (401, 403):
                    raise DiscoveryError("Adzuna rejected the API key (check ADZUNA_APP_ID / ADZUNA_APP_KEY).")
                for j in _json(r, "Adzuna").get("results", []):
                    predicted = str(j.get("salary_is_predicted") or "0") == "1"
                    pay = make_pay(j.get("salary_min"), j.get("salary_max"), "INR", "year",
                                   source="adzuna" if predicted else "posting", confidence="low" if predicted else "high",
                                   note="Adzuna's estimate (the ad states no salary)" if predicted else "Stated in the ad")
                    out.append(
                        RawPosting(
                            source="adzuna",
                            external_id=str(j.get("id") or ""),
                            url=j.get("redirect_url"),
                            title=strip_tags(j.get("title")),
                            company=strip_tags((j.get("company") or {}).get("display_name")),
                            location=strip_tags((j.get("location") or {}).get("display_name")) or None,
                            description=strip_tags(j.get("description")),
                            posted_at=parse_iso(j.get("created")),
                            india_checked=True,
                            pay=pay,
                        )
                    )
    return out


# ------------------------------------------------------------------ Jooble
_jooble_host: str | None = None  # the host that accepted the key, remembered between checks


def fetch_jooble(terms: SearchTerms) -> list[RawPosting]:
    global _jooble_host
    s = get_settings()
    if not s.jooble_api_key:
        return []
    out: list[RawPosting] = []
    with client() as c:

        def call(host: str, body: dict) -> httpx.Response:
            return c.post(f"https://{host}/api/{s.jooble_api_key}", json=body, headers={"Content-Type": "application/json"})

        for role in terms.queries[:3]:
            for place in (terms.places or ["India"])[:2]:  # ≤6 calls per run; the free key allows 100 a day
                body = {"keywords": role, "location": place, "page": 1}
                if _jooble_host:
                    r = call(_jooble_host, body)
                else:
                    # Keys are issued per country site; try the configured host, then the India one.
                    for host in dict.fromkeys([s.jooble_host, "in.jooble.org", "jooble.org"]):
                        r = call(host, body)
                        if r.status_code not in (401, 403, 404):
                            _jooble_host = host
                            break
                if r.status_code in (401, 403):
                    raise DiscoveryError(
                        "Jooble rejected the API key (JOOBLE_API_KEY). Keys are per country: get an India key at "
                        "in.jooble.org/api/about."
                    )
                if r.status_code == 429:
                    raise DiscoveryError("Jooble's daily limit is used up; it resets at midnight UTC.")
                for j in _json(r, "Jooble").get("jobs") or []:
                    out.append(
                        RawPosting(
                            source="jooble",
                            external_id=str(j.get("id") or ""),
                            url=j.get("link"),
                            title=strip_tags(j.get("title")),
                            company=strip_tags(j.get("company")),
                            location=strip_tags(j.get("location")) or None,
                            description=strip_tags(j.get("snippet")),
                            posted_at=parse_iso(j.get("updated")),
                            india_checked=True,
                            pay=parse_pay(strip_tags(j.get("salary")), assume_pay=True),
                        )
                    )
    return out


# ------------------------------------------------------------------ Himalayas (remote jobs)
def fetch_himalayas(terms: SearchTerms) -> list[RawPosting]:
    """Remote jobs open to candidates in India. Himalayas' terms: link to its listing and credit it."""
    found: dict[str, dict] = {}
    with client() as c:
        for q in terms.queries[:3]:
            params: dict[str, Any] = {"q": q, "sort": "recent"}
            if terms.india:
                params["country"] = "IN"
            r = c.get("https://himalayas.app/jobs/api/search", params=params)
            if r.status_code == 400 and "country" in params:
                params.pop("country")
                r = c.get("https://himalayas.app/jobs/api/search", params=params)
            for j in _json(r, "Himalayas").get("jobs") or []:
                found.setdefault(str(j.get("guid") or j.get("applicationLink") or j.get("title")), j)
    out = []
    for gid, j in found.items():
        restr = j.get("locationRestrictions") or []
        names = [(x.get("name") if isinstance(x, dict) else str(x)) or "" for x in restr]
        codes = [(x.get("alpha2") or "").upper() for x in restr if isinstance(x, dict)]
        if restr and "IN" not in codes and not any(n.lower() == "india" for n in names):
            continue  # not open to people in India
        out.append(
            RawPosting(
                source="himalayas",
                external_id=gid[:120],
                url=j.get("applicationLink") or j.get("guid"),
                title=j.get("title") or "",
                company=j.get("companyName") or "",
                location="Remote (" + (", ".join(n for n in names[:3] if n) or "worldwide") + ")",
                description=_text(j.get("description")) or j.get("excerpt") or "",
                posted_at=_epoch(j.get("pubDate")),
                india_checked=True,
                pay=make_pay(j.get("minSalary"), j.get("maxSalary"), j.get("currency") or "USD",
                             {"annual": "year", "monthly": "month", "weekly": "week", "hourly": "hour"}.get(
                                 (j.get("salaryPeriod") or "annual").lower()),
                             note="Stated in the posting (Himalayas)"),
            )
        )
    return out


# ------------------------------------------------------------------ Hacker News "Who is hiring?"
_ROLE_WORDS = re.compile(
    r"engineer|developer|scien|\bml\b|machine learning|\bai\b|data|software|backend|frontend|full.?stack|devops|"
    r"\bsre\b|intern|research|firmware|embedded|mobile|android|ios",
    re.I,
)
_URLISH = re.compile(r"^(?:https?://|www\.)|^[\w.-]+\.(?:com|io|ai|co|dev|org|net|app|in|so|xyz|tech)(?:/\S*)?$", re.I)
_REMOTE_ELSEWHERE = re.compile(
    r"remote\s*\((?:us|usa|u\.s\.|eu|europe|uk|canada|americas|emea)[^)]*\)|\b(?:us|usa|eu|uk)[- ]only\b|"
    r"must (?:be|live) (?:in|based in) (?:the )?(?:us|usa|u\.s\.|europe|eu|uk|canada)",
    re.I,
)


def fetch_hn(terms: SearchTerms) -> list[RawPosting]:
    with client() as c:
        stories = _json(
            c.get("https://hn.algolia.com/api/v1/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 10}),
            "Hacker News",
        )
        story = next((h for h in stories.get("hits") or [] if "who is hiring" in (h.get("title") or "").lower()), None)
        if not story:
            return []
        sid = str(story.get("objectID"))
        data = _json(
            c.get("https://hn.algolia.com/api/v1/search", params={"tags": f"comment,story_{sid}", "hitsPerPage": 1000}),
            "Hacker News",
        )
    out = []
    for h in data.get("hits") or []:
        if str(h.get("parent_id")) != sid:
            continue  # replies, not job posts
        text, _ = html_to_text(h.get("comment_text") or "")
        parts = [p.strip() for p in re.split(r"\s+\|\s+", text.split("\n", 1)[0]) if p.strip()]
        if len(parts) < 2:
            continue
        india = is_indian(text)
        remote = bool(re.search(r"\bremote\b", text, re.I)) and not _REMOTE_ELSEWHERE.search(text)
        if not (india or (terms.remote_ok and remote)):
            continue
        role = next((p for p in parts[1:] if _ROLE_WORDS.search(p) and not _URLISH.search(p)), None)
        if not role:
            continue
        loc = next((p for p in parts[1:] if is_indian(p) or "remote" in p.lower()), None)
        out.append(
            RawPosting(
                source="hn",
                external_id=str(h.get("objectID")),
                url=f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                title=role[:200],
                company=parts[0][:120],
                location=loc or ("India" if india else "Remote"),
                description=text[:8000],
                posted_at=_epoch(h.get("created_at_i")),
                india_checked=india,
            )
        )
    return out


# ------------------------------------------------------------------ safe fetching of user-supplied links
def _resolve(host: str) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, None)]


def check_host(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise DiscoveryError("Only http(s) links can be imported.")
    host = parts.hostname.lower()
    if any(host == d or host.endswith("." + d) for d in NO_FETCH):
        raise DiscoveryError(
            "That site doesn't allow automated reading (and usually needs a login). Copy the job description and "
            "paste it as text instead."
        )
    try:
        addrs = _resolve(host)
    except socket.gaierror:
        raise DiscoveryError(f"Couldn't find {host}.")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if not ip.is_global:  # blocks localhost, private networks, link-local, metadata endpoints
            raise DiscoveryError("That address points to a private network, which isn't allowed.")


def safe_get(url: str, kinds: tuple[str, ...], max_bytes: int = 2_000_000) -> tuple[str, bytes, str | None]:
    """GET a public URL, re-checking every redirect hop. Returns (final_url, body, encoding)."""
    try:
        return _safe_get(url, kinds, max_bytes)
    except RobotsDisallowed as e:
        if "html" in kinds:
            raise RobotsDisallowed(e.host, message=(
                "That site asks automated tools not to read its pages (robots.txt). Copy the job description and "
                "paste it as text instead."
            )) from None
        raise RobotsDisallowed(e.host, message=f"{e.host} asks automated tools not to read this feed (robots.txt).") from None


def _safe_get(url: str, kinds: tuple[str, ...], max_bytes: int) -> tuple[str, bytes, str | None]:
    with client() as c:
        for _ in range(6):
            check_host(url)
            with c.stream("GET", url, headers={"Accept": "*/*"}) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code != 200:
                    raise DiscoveryError(f"The page returned {r.status_code}.")
                ctype = r.headers.get("content-type", "").lower()
                if not any(k in ctype for k in kinds):
                    raise DiscoveryError("That link isn't a web page." if "html" in kinds else "That link isn't a feed.")
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        break
                return url, body[:max_bytes], r.encoding
    raise DiscoveryError("Too many redirects.")


# ------------------------------------------------------------------ RSS / Atom feeds
_ATOM = "{http://www.w3.org/2005/Atom}"
_TITLE_AT = re.compile(r"^(?P<role>.+?)\s+(?:at|@)\s+(?P<company>[^|–-]+)$", re.I)
_TITLE_COLON = re.compile(r"^(?P<company>[^:]{2,60}):\s+(?P<role>.+)$")


def _feed_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
    except (TypeError, ValueError, IndexError):
        return parse_iso(value)


def fetch_rss(url: str) -> list[RawPosting]:
    final, body, _ = safe_get(url, ("xml", "rss", "atom", "text/plain"))
    if re.search(rb"<!DOCTYPE|<!ENTITY", body[:8192], re.I):
        raise DiscoveryError("That feed uses a document type declaration, which isn't supported.")
    try:
        root = ET.fromstring(body)
    except ET.ParseError:
        raise DiscoveryError("That link isn't a valid RSS or Atom feed.")
    host = (urlsplit(final).hostname or "feed").removeprefix("www.")
    items = root.findall(".//item") or root.findall(f".//{_ATOM}entry")
    out = []
    for it in items[:200]:
        def t(tag: str) -> str:
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""

        title = t("title") or t(f"{_ATOM}title")
        link = t("link")
        if not link:
            el = it.find(f"{_ATOM}link")
            link = el.get("href", "") if el is not None else ""
        desc = t("description") or t(f"{_ATOM}summary") or t(f"{_ATOM}content")
        company = t("{http://purl.org/dc/elements/1.1/}creator") or t("author") or t(f"{_ATOM}author/{_ATOM}name")
        role = title
        m = _TITLE_AT.match(title) or _TITLE_COLON.match(title)
        if m:
            role, company = m.group("role").strip(), company or m.group("company").strip()
        if not role:
            continue
        out.append(
            RawPosting(
                source=f"rss:{host}"[:60],
                external_id=(t("guid") or t(f"{_ATOM}id") or link)[:120] or None,
                url=link or None,
                title=role[:300],
                company=company[:200],
                description=_text(desc),
                posted_at=_feed_date(t("pubDate") or t(f"{_ATOM}updated") or t(f"{_ATOM}published")),
            )
        )
    return out


# ------------------------------------------------------------------ source tokens
KINDS = ("greenhouse", "lever", "ashby", "smartrecruiters", "workable", "workday", "eightfold", "oracle", "jibe", "amazon",
         "auto")
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def parse_source(text: str) -> str:
    """Turn a pasted careers link (or 'platform:name') into a source token like 'lever:cred'.

    A bare name ('razorpay') becomes 'auto:razorpay': the app looks for that company on Greenhouse, Lever,
    Ashby, Workable and SmartRecruiters the first time it checks.
    """
    s = text.strip()
    if not s:
        raise ValueError("Empty source.")
    m = re.match(r"^([a-z]+):(?!//)(.+)$", s)
    if m and m.group(1) in KINDS:
        kind, key = m.group(1), m.group(2).strip()
        if kind == "workday":
            return "workday:" + workday_site(key).key
        if kind == "eightfold":
            eightfold_host(key.lower())
            return f"eightfold:{key.lower()}"
        if kind == "oracle":
            return "oracle:" + oracle_site(key).key
        if kind == "jibe":
            return "jibe:" + jibe_host(key)
        if kind == "amazon":
            return "amazon"
        if not _SLUG.match(key):
            raise ValueError(f"'{key}' doesn't look like a {kind} name.")
        return f"{kind}:{key if kind == 'smartrecruiters' else key.lower()}"
    if s.lower() == "amazon":
        return "amazon"
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I) and not re.match(r"^https?://", s, re.I):
        raise ValueError("Only http(s) links work here.")
    if not re.match(r"^https?://", s) and "/" not in s and "." not in s:
        slug = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
        if not slug or not _SLUG.match(slug):
            raise ValueError(f"'{s}' isn't a careers link or company name.")
        return f"auto:{slug}"
    url = s if re.match(r"^https?://", s) else "https://" + s
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    segs = [p for p in parts.path.split("/") if p]
    first = segs[0] if segs else ""
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"):
        slug = (parse_qs(parts.query).get("for") or [None])[0] if first == "embed" else first
        if slug and _SLUG.match(slug):
            return f"greenhouse:{slug.lower()}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and _SLUG.match(first):
        return f"lever:{first.lower()}"
    if host == "jobs.ashbyhq.com" and _SLUG.match(first):
        return f"ashby:{first.lower()}"
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and _SLUG.match(first):
        return f"smartrecruiters:{first}"
    if host == "apply.workable.com" and _SLUG.match(first) and first not in ("api", "j"):
        return f"workable:{first.lower()}"
    if host.endswith(".workable.com") and host.count(".") == 2 and host.split(".")[0] not in ("www", "apply", "jobs"):
        return f"workable:{host.split('.')[0]}"
    if host.endswith(".myworkdayjobs.com") or host.endswith(".myworkdaysite.com"):
        return "workday:" + workday_site(url).key
    if _ORACLE_HOST.match(host) and "/sites/" in parts.path:
        return "oracle:" + oracle_site(url).key
    if host in ("www.amazon.jobs", "amazon.jobs"):
        return "amazon"
    if host in EIGHTFOLD_HOSTS.values():
        domain = next(d for d, h in EIGHTFOLD_HOSTS.items() if h == host)
        return f"eightfold:{domain}"
    if host.endswith(".eightfold.ai"):
        # Most careers links carry the company's domain; without it, the site's name is the usual guess
        # (stmicroelectronics.eightfold.ai answers for stmicroelectronics.com).
        domain = (parse_qs(parts.query).get("domain") or [None])[0] or f"{host.split('.')[0]}.com"
        eightfold_host(domain.lower())
        return f"eightfold:{domain.lower()}"
    if any(host == d or host.endswith("." + d) for d in NO_FETCH):
        raise ValueError(f"{host} can't be read automatically; turn on its job-alert emails instead.")
    raise ValueError(
        f"Couldn't tell which hiring platform {host} uses. Open a job on that site and paste the link of the "
        "application page (it often lives on greenhouse.io, lever.co, ashbyhq.com, myworkdayjobs.com, "
        "smartrecruiters.com, workable.com or oraclecloud.com)."
    )


def board_label(token: str) -> str:
    """Which of a company's boards a token is, for companies with several (a Workday tenant's sites)."""
    kind, _, key = token.partition(":")
    if kind == "workday":
        try:
            return _title(workday_site(key).site)
        except ValueError:
            return key
    return key.rsplit("/", 1)[-1] or kind


def platform_name(token: str) -> str:
    kind = token.split(":", 1)[0]
    return {
        "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "smartrecruiters": "SmartRecruiters",
        "workable": "Workable", "workday": "Workday", "eightfold": "Careers site", "oracle": "Oracle careers site",
        "jibe": "Careers site", "amazon": "Amazon careers",
        "auto": "auto-detect",
    }.get(kind, kind)


def careers_page(token: str) -> str | None:
    kind, _, key = token.partition(":")
    try:
        return {
            "greenhouse": lambda: f"https://boards.greenhouse.io/{key}",
            "lever": lambda: f"https://jobs.lever.co/{key}",
            "ashby": lambda: f"https://jobs.ashbyhq.com/{key}",
            "smartrecruiters": lambda: f"https://jobs.smartrecruiters.com/{key}",
            "workable": lambda: f"https://apply.workable.com/{key}/",
            "workday": lambda: workday_site(key).careers_url,
            "eightfold": lambda: f"https://{eightfold_host(key)}/careers?domain={key}",
            "oracle": lambda: oracle_site(key).careers_url,
            "jibe": lambda: f"https://{jibe_host(key)}{JIBE_JOBS_PATH.get(jibe_host(key), '/careers-home/jobs')}"
                            "?location=India",
            "amazon": lambda: "https://www.amazon.jobs/en/search?normalized_country_code%5B%5D=IND",
        }[kind]()
    except (KeyError, ValueError):
        return None


def fetch_token(token: str, company: str | None, terms: SearchTerms) -> list[RawPosting]:
    kind, _, key = token.partition(":")
    if kind == "greenhouse":
        return fetch_greenhouse(key, company)
    if kind == "lever":
        return fetch_lever(key, company)
    if kind == "ashby":
        return fetch_ashby(key, company)
    if kind == "smartrecruiters":
        return fetch_smartrecruiters(key, company, terms)
    if kind == "workable":
        return fetch_workable(key, company)
    if kind == "workday":
        return fetch_workday(key, company, terms)
    if kind == "eightfold":
        return fetch_eightfold(key, company, terms)
    if kind == "oracle":
        return fetch_oracle(key, company, terms)
    if kind == "jibe":
        return fetch_jibe(key, company, terms)
    if kind == "amazon":
        return fetch_amazon(terms)
    raise DiscoveryError(f"Unknown source '{token}'.")


def detect(slug: str) -> str | None:
    """Find which platform hosts a company's job board, given its name as it appears in careers links."""
    s = slug.strip().lower()
    if not _SLUG.match(s):
        return None
    variants = list(dict.fromkeys([s, s.replace("-", ""), s.replace(" ", "")]))

    # A board only counts when it lists at least one opening: Workable answers any account name with an empty
    # list, and companies that moved on often leave an empty board behind on their old platform.
    def listed(r: httpx.Response, key: str | None) -> bool:
        if r.status_code != 200:
            return False
        data = r.json()
        items = data if key is None else (data.get(key) if isinstance(data, dict) else None)
        return isinstance(items, list) and len(items) > 0

    def greenhouse(c: httpx.Client, v: str) -> str | None:
        return f"greenhouse:{v}" if listed(c.get(f"https://boards-api.greenhouse.io/v1/boards/{v}/jobs"), "jobs") else None

    def lever(c: httpx.Client, v: str) -> str | None:
        r = c.get(f"https://api.lever.co/v0/postings/{v}", params={"mode": "json", "limit": 1})
        return f"lever:{v}" if listed(r, None) else None

    def ashby(c: httpx.Client, v: str) -> str | None:
        return f"ashby:{v}" if listed(c.get(f"https://api.ashbyhq.com/posting-api/job-board/{v}"), "jobs") else None

    def workable(c: httpx.Client, v: str) -> str | None:
        return f"workable:{v}" if listed(c.get(f"https://apply.workable.com/api/v1/widget/accounts/{v}"), "jobs") else None

    def smartrecruiters(c: httpx.Client, v: str) -> str | None:
        for cid in dict.fromkeys([v, v.capitalize()]):
            r = c.get(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings", params={"limit": 1})
            if r.status_code == 200 and int((r.json() or {}).get("totalFound") or 0) > 0:
                return f"smartrecruiters:{cid}"
        return None

    # Network errors propagate (so a flaky connection isn't remembered as "no board found"). An odd response,
    # or a platform whose robots.txt says no, only rules out that one platform.
    with client() as c:
        for v in variants:
            for probe in (greenhouse, lever, ashby, workable, smartrecruiters):
                try:
                    found = probe(c, v)
                except (ValueError, TypeError, AttributeError, DiscoveryError):
                    continue
                if found:
                    return found
    return None
