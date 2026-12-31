"""What every source shares: the posting and search-term types, the errors, and small parsing helpers."""

import html as htmllib
import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from ...blocked_sites import BLOCKED_MESSAGE
from ...blocked_sites import NO_FETCH as NO_FETCH  # re-exported: the one list lives in app/blocked_sites.py
from ...blocked_sites import never_read as never_read
from ...textutil import html_to_text, parse_iso, strip_tags
from ..pay import Pay

log = logging.getLogger("uvicorn.error")

UA = "JobTracker/1.0 (personal job-search tool)"
PAGE_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
XML_HEADERS = {"Accept": "application/rss+xml,application/xml,text/xml;q=0.9,*/*;q=0.8"}

INDIAN_CITIES = (
    "bangalore", "bengaluru", "hyderabad", "secunderabad", "pune", "mumbai", "thane", "chennai", "delhi", "noida",
    "gurgaon", "gurugram", "ghaziabad", "faridabad", "kolkata", "ahmedabad", "gandhinagar", "jaipur", "chandigarh",
    "mohali", "panchkula", "kochi", "cochin", "indore", "coimbatore", "trivandrum", "thiruvananthapuram", "nagpur",
    "mysore", "mysuru", "vadodara", "bhubaneswar", "lucknow", "visakhapatnam", "vizag", "goa", "surat",
)
_WIDER = ("india", "ncr", "karnataka", "maharashtra", "telangana", "tamil nadu", "haryana", "uttar pradesh", "kerala",
          "gujarat", "west bengal", "rajasthan", "odisha", "andhra pradesh")
_INDIAN_RX = re.compile(r"\b(?:" + "|".join(INDIAN_CITIES + _WIDER) + r")\b", re.I)
_IN_CODE = re.compile(r"(?:^|[\s,/(|-])(?:IN|IND)(?=$|[\s,/)|-])")  # "Bengaluru, KA, IN", "IN, KA, Bengaluru"
# "IN" is also Indiana's code. Americans write "Mooresville, IN"; an Indian address has its state in between, or a city above.
_US = re.compile(r"\b(?:USA?|United States|Indiana|Indianapolis)\b|(?:^|;)[^,;]+,\s*IN\b")
HOST = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def is_indian(location: str | None) -> bool:
    if not location:
        return False
    return bool(_INDIAN_RX.search(location) or (_IN_CODE.search(location) and not _US.search(location)))


# What reading an answer of an unexpected shape raises.
BAD_DATA = (ValueError, LookupError, TypeError, AttributeError)


class DiscoveryError(RuntimeError):
    """A source couldn't be read. The message is shown to the user, so it never contains keys or URLs."""


class BlockedSite(DiscoveryError):
    """A request to a site the app never reads (blocked_sites.py). Raised by the HTTP client itself."""

    def __init__(self, host: str):
        self.host = host
        super().__init__(BLOCKED_MESSAGE)


class PrivateAddress(DiscoveryError):
    """A link that leads to this computer or a private network, which the app never fetches."""

    def __init__(self) -> None:
        super().__init__("That address points to a private network, which isn't allowed.")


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


class BotCheck(DiscoveryError):
    """The site answered with a bot check (Cloudflare's "Just a moment..." page and the like) instead of its jobs. A
    person's browser gets past these by running the page's script; the app doesn't try, and leaves the site alone for
    a few hours."""

    def __init__(self, host: str):
        self.host = host
        super().__init__(f"{host} answered with a bot check instead of its jobs. The app doesn't try to get past these, "
                         "so it was skipped and is tried again in a few hours.")


class SlowDown(DiscoveryError):
    """The site (for Workday: the data centre the company's site runs on) rate-limited the app a moment ago, so
    no more requests go there for a while."""

    def __init__(self, host: str, centre: str | None = None):
        self.host = host
        who = f"{host}: Workday's {centre} servers, which also run this site," if centre else host
        super().__init__(f"{who} rate-limited the app a moment ago, so it was skipped this time. "
                         "It's retried on the next check.")


class _MadeWhenRead:
    """A text that may be given as a function that makes it: the function runs the first time the text is read, if it
    ever is. Turning a job's HTML into text was two thirds of a check's work, and most of what a company lists isn't
    for you, so only the openings worth storing need theirs."""

    def __set_name__(self, owner: type, name: str) -> None:
        self.kept = f"_{name}"

    def __get__(self, raw: Any, owner: type | None = None) -> str | None:
        value = vars(raw).get(self.kept) if raw is not None else None  # asked of the class, it's the field's default
        if callable(value):
            try:
                value = value() or None
            except BAD_DATA as e:
                log.info("A description from %s couldn't be read: %r", raw.source, e)
                value = None
            vars(raw)[self.kept] = value
        return value

    def __set__(self, raw: Any, value: str | Callable[[], str | None] | None) -> None:
        vars(raw)[self.kept] = value


@dataclass
class RawPosting:
    source: str
    title: str
    company: str
    location: str | None = None
    url: str | None = None
    description: _MadeWhenRead = _MadeWhenRead()  # its text, or partial(_text, html)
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
    google: list[str] = field(default_factory=list)  # whole searches for Google for Jobs, taken in turn (fetching.google_searches)
    sweep: list[str] = field(default_factory=list)  # companies the app can't read, searched on Google for Jobs (fetching.out_of_reach)


class PartialResults(DiscoveryError):
    """A source stopped part-way (e.g. rate-limited on a later page): keep what it listed before that."""

    def __init__(self, message: str, raws: list["RawPosting"]):
        super().__init__(message)
        self.raws = raws


def kind_of(source: str) -> str:
    """What reads a source: "workday" for workday:adobe.wd5/External, "alert" for alert:linkedin, "adzuna" for itself."""
    return source.split(":", 1)[0]


def _title(slug: str) -> str:
    return re.sub(r"[-_]+", " ", slug).strip().title()


def site_host(key: str) -> str:
    """A careers site's address, from the address itself or a link to any page on it."""
    host = re.sub(r"^https?://", "", key.strip().lower()).split("/")[0]
    if not HOST.match(host):
        raise ValueError(f"'{key}' isn't a careers site address (like careers.arm.com).")
    return host


def _ok(r: httpx.Response, what: str) -> httpx.Response:
    """The answer, if it is one. Otherwise the error that says what's wrong: not found, rate-limited, refused..."""
    if r.status_code == 404:
        raise BoardNotFound(f"{what}: not found (the link or name may have changed).")
    if r.status_code == 429:
        raise DiscoveryError(f"{what}: rate-limited; it will be retried on the next check.")
    if r.status_code in (401, 403):
        raise DiscoveryError(f"{what}: access refused ({r.status_code}).")
    if r.status_code >= 300:
        raise DiscoveryError(f"{what}: returned {r.status_code}.")
    return r


def _json(r: httpx.Response, what: str) -> Any:
    try:
        return _ok(r, what).json()
    except ValueError:
        raise DiscoveryError(f"{what}: didn't return job data.") from None


def _text(html: str | None) -> str:
    return html_to_text(html) if html and "<" in html else strip_tags(html)


def _escaped(html: str | None) -> str:
    """The text of HTML that was escaped once more on its way here."""
    return _text(htmllib.unescape(html or ""))


def _texts(parts: Iterable[str | None]) -> str:
    """Several pieces of HTML as one text, the empty ones left out."""
    return "\n\n".join(t for t in map(_text, parts) if t)


def _epoch(value: Any) -> datetime | None:
    try:
        return datetime.fromtimestamp(float(value), tz=UTC).replace(tzinfo=None) if value else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _join(parts: Iterable[str | None], sep: str = ", ") -> str:
    return sep.join(dict.fromkeys(p.strip() for p in parts if p and p.strip()))


def _with(place: str, word: str | None) -> str:
    """A place with a country (or "Remote") added, unless it says so already."""
    return _join([place, word]) if word and word.lower() not in place.lower() else place


def _dated(value: str | None, form: str) -> datetime | None:
    """A date a site writes its own way: `form` is strptime's."""
    try:
        return datetime.strptime((value or "").strip(), form)
    except ValueError:
        return None


def parse_xml(body: bytes, what: str) -> ET.Element:
    """Parse an XML feed. Documents that declare a DTD or entities are refused (no entity-expansion tricks)."""
    if re.search(rb"<!DOCTYPE|<!ENTITY", body[:8192], re.I):
        raise DiscoveryError(f"{what} uses a document type declaration, which isn't supported.")
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        raise DiscoveryError(f"{what} didn't return a valid XML feed.") from None


def xml_text(el: ET.Element | None, path: str) -> str:
    """The stripped text at `path` under `el`, or ''."""
    found = el.find(path) if el is not None else None
    return (found.text or "").strip() if found is not None and found.text else ""


def feed_date(value: str | None) -> datetime | None:
    """A feed's date (RFC 822 as in RSS, or ISO 8601 as in Atom) as naive UTC."""
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        return dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt
    except (TypeError, ValueError, IndexError):
        return parse_iso(value)
