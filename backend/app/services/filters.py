"""Whether a posting fits your search: title, level, department, age and place.

Used when a check stores postings (discovery.py), when alert emails add them (postings.add_postings), and when
Discover lists stored ones (posting_visible), so all three follow the same rules.
"""

import re
from datetime import date, datetime, time, timedelta
from functools import lru_cache

from sqlalchemy import func

from ..clock import utcnow
from ..job_pages import anybodys_form, host_of, same_link, takes_applications
from ..models import JobPosting
from ..user_settings import Preferences
from .fit import (
    apply_by,
    is_internship,
    non_tech,
    over_level,
    remote_open_to_india,
    stated_years,
    takes,
    too_senior,
    up_since,
    years_named,
)
from .sources import INDIAN_CITIES, PLATFORMS, RawPosting, is_indian, kind_of

_ENGINEERING = (
    r"engineer|developer|scien|analyst|\bml\b|machine learning|\bai\b|software|\bsde\b|\bswe\b|embedded|"
    r"firmware|programmer|devops|\bsre\b|backend|frontend|full.?stack|quant|vlsi|"
    r"hardware|asic|fpga|silicon|verification|validation|robotics|technical staff|\bmts\b|architect|"
    r"\bengr\b|\bsdet\b|\bdev\b|linux"
)
ENGINEERING_TITLE = re.compile(_ENGINEERING, re.I)
TECH_TITLE = re.compile(rf"{_ENGINEERING}|data|research|intern|graduate|trainee", re.I)  # or may turn out to be
# Hiring platforms whose listings come straight from the company (their links go to the application itself).
COMPANY_KINDS = tuple(PLATFORMS)
NCR = ("delhi", "new delhi", "noida", "greater noida", "gurugram", "ghaziabad", "faridabad", "ncr")
_SYNONYMS = {
    "bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata",
    "trivandrum": "thiruvananthapuram", "mysore": "mysuru", "cochin": "kochi", "vizag": "visakhapatnam",
    "noid": "noida", "blr": "bengaluru", "bngl": "bengaluru", "chnn": "chennai",  # office codes: "IND NOID C-25 SEC-62 TWR 1"
}

# Why a posting was left out; the Sources tab counts these per source.
DROP_REASONS = {
    "level": "above your level",
    "internship": "an internship",
    "department": "not an engineering role",
    "location": "somewhere else",
    "age": "too old",
    "excluded": "a title you skip",
    "title": "no title",
    "same": "a job you have from elsewhere",
}


@lru_cache(maxsize=4096)  # place names repeat across postings and list loads
def canon_place(s: str) -> str:
    """A place name in lower case, with old city names replaced by current ones (Bangalore → bengaluru)."""
    s = s.lower()
    for a, b in _SYNONYMS.items():
        s = re.sub(rf"\b{a}\b", b, s)
    return s


_CITY = re.compile(rf"\b(?:{'|'.join(sorted({canon_place(c) for c in INDIAN_CITIES}))})\b")


def cities_in(place: str | None) -> frozenset[str]:
    """The Indian cities a place names, by their current names. None in "India" or "Karnataka"."""
    return frozenset(_CITY.findall(canon_place(place or "")))


_NO_CITY = re.compile(r"\b(?:india|ind?|multiple|various|several|all|any|anywhere|across|pan|locations?|cities|offices?)\b|[^a-z]+")


def only_the_country(place: str) -> bool:
    """A place (canon_place) that says no more than India, so it could be any city: "India, Multiple Locations", "PAN India"."""
    return bool(re.search(r"\bind(?:ia)?\b|^\s*in\s*$", place)) and not _NO_CITY.sub("", place)


def location_ok(location: str | None, prefs: Preferences, india_checked: bool = False) -> bool:
    if not location or not location.strip():
        return True  # unknown: keep it (the source either filtered by country or gave no location)
    wanted = [canon_place(x) for x in prefs.locations if x.strip()]
    if not wanted:
        return True
    loc = canon_place(location)
    if only_the_country(loc):
        return True
    if "remote" in loc:
        if not prefs.remote_ok:
            # An office in an Indian city that also allows remote ("Bengaluru, India, Remote") is a job in India. Only
            # "India (Remote)" or "Remote - India" names no office, so it still counts as remote.
            in_a_city = "india" in wanted and is_indian(re.sub(r"\b(?:india|remote)\b", " ", location, flags=re.I))
            return any(w in loc for w in wanted if w != "india") or in_a_city or (india_checked and "india" in wanted)
        return remote_open_to_india(location)
    for w in wanted:
        if w == "india" and (is_indian(location) or india_checked):
            return True
        if w in NCR and any(n in loc for n in NCR):
            return True
        if w != "india" and w in loc:
            return True
    return False


def city_match(location: str | None, places: list[str]) -> bool:
    """The posting is in one of your cities (places: your locations, canonicalised); "India" alone doesn't count."""
    loc = canon_place(location or "")
    return bool(loc) and any((pl in loc) or (pl in NCR and any(x in loc for x in NCR)) for pl in places if pl != "india")


def wants_all_india(prefs: Preferences) -> bool:
    """You listed "India" itself: track jobs anywhere in the country, with your cities (if any) ranked first."""
    return any(canon_place(x) == "india" for x in prefs.locations if x.strip())


def outside_cities(location: str | None, prefs: Preferences) -> bool:
    """Tracking all of India with cities listed, and this job is in a named place that isn't one of them. A job whose
    place is only "India", is remote, or has no place isn't outside: nothing says it is elsewhere."""
    if not wants_all_india(prefs):
        return False
    cities = [c for c in (canon_place(x) for x in prefs.locations if x.strip()) if c not in ("india", "remote")]
    loc = canon_place(location or "").strip()
    if not cities or not loc or "remote" in loc or only_the_country(loc):
        return False
    return not city_match(location, cities)


def origin_of(source: str) -> str:
    """Where a posting came from, for Discover's "where from" filter: a company's own careers site ("company"), a
    job-alert email ("alerts"), or a job board or feed ("boards")."""
    kind = kind_of(source)
    if kind in COMPANY_KINDS:
        return "company"
    return "alerts" if kind in ("alert", "email") else "boards"


def listed_on(p: JobPosting | RawPosting) -> str | None:
    """The site whose page a job's link opens, when that page only lists the job: a job board or a job blog, not the company or
    the hiring platform it uses."""
    if not p.url or origin_of(p.source) == "company" or company_source(p.source) or takes_applications(p.url, p.company):
        return None
    return host_of(p.url)


def by_a_listing(p: JobPosting, url: str | None) -> bool:
    """Whether this address of a job was found through a page or an email that only lists it: by a search, or on a blog whose link
    you imported. The rest you gave, or the company's own list did."""
    if origin_of(p.source) == "company":
        return False
    return same_link(url, p.twin_url) or (p.source != "manual" and same_link(url, p.url))


def unproven_form(p: JobPosting) -> bool:
    """Whether a job leads to a form that anybody can make, and nothing but a listing says that it's the company's."""
    way = p.twin_url or p.url
    return anybodys_form(way) and by_a_listing(p, way)


def on_its_own_site(p: RawPosting | JobPosting) -> bool:
    """Whether a job was found on the company's own site, in its list or by a link to its page, or is followed there. Not by a form:
    anybody can make one."""
    if origin_of(p.source) == "company":
        return True
    twin = p.twin_url if isinstance(p, JobPosting) else None
    return not anybodys_form(twin or p.url) and (twin is not None or takes_applications(p.url, p.company))


def posted_on(p: RawPosting | JobPosting) -> datetime | None:
    """When a job was posted. An ad on a job board can say so itself, and that counts: the date that Google gives with it can be when
    it last looked. Ads of July stood 10th and 11th on Kush's list, one of them with a date in December (31 Dec 2026). The text of a company's own
    posting says nothing about it."""
    if origin_of(p.source) != "boards" or not p.description:
        return p.posted_at
    said = up_since(p.description, (getattr(p, "fetched_at", None) or utcnow()).date())
    days = (p.posted_at, datetime.combine(said, time()) if said else None)
    return min((day for day in days if day), default=None)


def last_day(p: JobPosting) -> date | None:
    """The last day to apply for a job, when it names one. Its company still listing it after that day means that it gave more
    time; a job board leaves old ones up."""
    day = apply_by(f"{p.title}\n{p.description or ''}", (posted_on(p) or p.fetched_at or utcnow()).date())
    more_time = day and p.seen_at and p.seen_at.date() > day and origin_of(p.source) == "company"
    return None if more_time else day


def company_source(source: str) -> bool:
    """Whether a source lists every department of one employer, so non-engineering titles need filtering out."""
    return kind_of(source) in COMPANY_KINDS + ("hn", "rss", "himalayas")


def filter_reason(
    p: RawPosting | JobPosting, prefs: Preferences, company: bool, check_location: bool = True, india_checked: bool = False
) -> str | None:
    """None when the posting fits your search, else the first reason it doesn't (a DROP_REASONS key)."""
    title = (p.title or "").lower().strip()
    if not title:
        return "title"
    if any(k.strip() and k.strip().lower() in title for k in prefs.exclude_keywords):
        return "excluded"
    if too_senior(title, prefs.level):
        return "level"
    if company and not TECH_TITLE.search(title) and not any(r.lower() in title for r in prefs.roles):
        return "department"  # company boards list every department
    if non_tech(title, prefs.roles):
        return "department"
    india = india_checked or bool(getattr(p, "india_checked", False))
    if check_location and not location_ok(p.location, prefs, india):
        return "location"
    # Only ads elsewhere get too old, because they often outlive the job. What the company's own site has is open, however long ago it was
    # posted, and a check that finds it gone closes it. Last, because it may need the ad's text: one that names your year isn't too old,
    # because programmes open in September for next summer's graduates.
    long_ago = utcnow() - timedelta(days=prefs.max_age_days)
    if not on_its_own_site(p) and (day := posted_on(p)) and day < long_ago and not takes(years_named(p), prefs.graduates_in):
        return "age"
    return None


# How long since a check last confirmed a job (found it listed, or looked it up and found it open) decides where it
# shows: tagged "not checked in N days" (from 4, in the website), then moved from New to Unverified, then expired. A site the app can't read
# (a bot check, an outage) stops confirming its jobs, and they'd otherwise stay in New for good; a job its site still
# lists is confirmed at every check and stays, however long ago it was first found.
UNVERIFIED_HIDE_DAYS = 10  # moved from New to Unverified: it may be gone
EXPIRE_DAYS = 30  # a new posting is marked expired (discovery._expire_stale)


def last_confirmed(p: JobPosting) -> datetime | None:
    """When a check last confirmed the job; when it was first found, if none has since."""
    return p.seen_at or p.fetched_at


LAST_CONFIRMED = func.coalesce(JobPosting.seen_at, JobPosting.fetched_at)  # last_confirmed, in a query


def unverified_days(p: JobPosting, now: datetime | None = None) -> int:
    """Days since a check last confirmed the job."""
    last = last_confirmed(p)
    return max(0, ((now or utcnow()) - last).days) if last else 0


def fits_search(p: JobPosting, prefs: Preferences) -> bool:
    """Whether a stored posting's title, age and place still fit your search. Jobs you imported yourself always do."""
    kind = kind_of(p.source)
    if kind == "manual":
        return True
    return filter_reason(p, prefs, company_source(p.source), check_location=kind not in ("alert", "email")) is None


def left_out(p: JobPosting, prefs: Preferences) -> str | None:
    """Why a job that fits your search is kept off your lists because you asked for that (Settings → What to look for):
    "level" or "internship", as in DROP_REASONS; None when it isn't. Such jobs stay stored, so showing them again works at
    once. Jobs you imported yourself always show."""
    if kind_of(p.source) == "manual":
        return None
    if prefs.hide_over_level and over_level(stated_years(p.description), prefs.level):
        return "level"
    if prefs.hide_internships and prefs.level != "intern" and is_internship(p.title, p.description):
        return "internship"
    return None


def fits_settings(p: JobPosting, prefs: Preferences) -> bool:
    """Whether a stored posting still fits your current settings."""
    return fits_search(p, prefs) and left_out(p, prefs) is None


def is_unverified(p: JobPosting, now: datetime | None = None) -> bool:
    return not p.source.startswith("manual") and unverified_days(p, now) >= UNVERIFIED_HIDE_DAYS


def posting_visible(p: JobPosting, prefs: Preferences) -> bool:
    """Whether a stored posting belongs in Discover's New list: it fits your current settings (the list follows them
    when you change them), and a check has confirmed it lately. Jobs you imported yourself always show."""
    return fits_settings(p, prefs) and not is_unverified(p)
