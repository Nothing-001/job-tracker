"""Companies' own careers pages, read one by one ("site:<name>").

Their hiring system has no shared public feed, so each has a small reader of its own: it reads only what the
page itself shows or loads for a visitor, through the same polite client as every other source (robots.txt, pacing,
retry on 429, stop on a bot check). A company is added here only after its robots.txt and terms were read and
allow it. A reader lists the whole board or India's part of it, which also tells the closing rules what a job
missing from a check means.
"""

import html as _html
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote_plus

from .base import DiscoveryError, RawPosting, SearchTerms, _join, _text, is_indian
from .polite import _send, client

PAGE_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}


@dataclass(frozen=True)
class CareersPage:
    name: str
    careers: str  # the page a person opens
    fetch: Callable[[str, SearchTerms | None], list[RawPosting]]


def _page(url: str, what: str, **kw) -> str:
    with client() as c:
        r = _send(c, "GET", url, headers=PAGE_HEADERS, **kw)
    if r.status_code == 404:
        raise DiscoveryError(f"{what}: its careers page wasn't found (the site may have moved).")
    if r.status_code >= 300:
        raise DiscoveryError(f"{what}: its careers page returned {r.status_code}.")
    return r.content.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ D. E. Shaw India
# Every opening is on the careers page itself, tagged with the office codes of the India offices.
_DESHAW = "https://www.deshawindia.com"
_DESHAW_OFFICES = {"HYD": "Hyderabad", "BLR": "Bengaluru", "GGM": "Gurugram"}
_DESHAW_JOB = re.compile(r'<div class="job" data-job-id="(\d+)">(.*?)(?=<div class="job" data-job-id="|$)', re.S)


def fetch_deshaw(key: str, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "D. E. Shaw India careers"
    page = _page(f"{_DESHAW}/careers", what)
    out = []
    for job_id, block in _DESHAW_JOB.findall(page):
        href = re.search(r'<a [^>]*href="(/careers/[^"#?]+)"', block)
        name = re.search(r'class="job-display-name">(.*?)</span>', block, re.S)
        if not href or not name or "/all-positions-in-" in href.group(1):  # those are category pages, not openings
            continue
        category = re.search(r'class="category">(.*?)</p>', block, re.S)
        offices = re.search(r'class="location">(.*?)</span>', block, re.S)
        summary = re.search(r'class="job-display-name">.*?</span><span>(.*?)</span>', block, re.S)
        places = [_DESHAW_OFFICES.get(code.strip(), code.strip()) for code in _html.unescape(offices.group(1)).split("/")] if offices else []
        out.append(RawPosting(
            source="site:deshaw", external_id=job_id, url=_DESHAW + href.group(1),
            title=_text(_html.unescape(name.group(1))).strip(),
            company="D. E. Shaw India", location=_join(places, "; ") or None,
            description=_join([_text(_html.unescape(category.group(1))) if category else None,
                               _text(_html.unescape(summary.group(1))) if summary else None], "\n\n") or None,
            india_checked=True,  # these offices are all in India
        ))
    if not out:
        raise DiscoveryError(f"{what}: no openings were found on the page (it may have changed).")
    return out


# ------------------------------------------------------------------ Google Careers
# The results page carries its first 20 jobs as data in the page itself. Its robots.txt keeps automated tools off
# the page=N links, so a check reads page one of one search per role you look for (and one with no role), never more:
# a listing of what those searches found, not of everything Google has open.
_GOOGLE = "https://www.google.com/about/careers/applications/jobs/results"
_GOOGLE_DATA = re.compile(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel", re.S)
_GOOGLE_SLUG = re.compile(r"jobs/results/(\d+)-([a-z0-9-]+)")


def fetch_google_careers(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "Google careers"
    queries = ["", *[q for q in (terms.queries[:3] if terms else []) if q]]
    found: dict[str, RawPosting] = {}
    for q in queries:
        page = _page(f"{_GOOGLE}/?location=India" + (f"&q={quote_plus(q)}" if q else ""), what)
        slugs = dict(_GOOGLE_SLUG.findall(page))
        m = _GOOGLE_DATA.search(page)
        if not m:
            raise DiscoveryError(f"{what}: the page didn't carry its job data (it may have changed).")
        try:
            jobs = json.loads(m.group(1))[0] or []
        except (ValueError, IndexError, TypeError):
            raise DiscoveryError(f"{what}: the page's job data wasn't in the expected form.") from None
        for j in jobs:
            try:
                jid, title = str(j[0]), str(j[1])
                places = [str(loc[0]) for loc in (j[9] or []) if loc and loc[0]]
                stamp = j[12][0] if isinstance(j[12], list) and j[12] else None
                detail = [(x[1] if isinstance(x, list) and len(x) > 1 else "") for x in (j[3], j[4])]
            except (IndexError, TypeError, KeyError):
                continue
            location = _join(places, "; ")
            if jid in found or not title or not is_indian(location):
                continue
            slug = slugs.get(jid)
            found[jid] = RawPosting(
                source="googlecareers:india", external_id=jid, title=title, company="Google", location=location or None,
                url=f"{_GOOGLE}/{jid}" + (f"-{slug}" if slug else ""),
                description="\n\n".join(t for t in (_text(d) for d in detail) if t) or None,
                posted_at=datetime.fromtimestamp(stamp, tz=UTC).replace(tzinfo=None) if isinstance(stamp, int) else None,
                india_checked=True,
            )
    return list(found.values())


SITES: dict[str, CareersPage] = {
    "deshaw": CareersPage("D. E. Shaw India", f"{_DESHAW}/careers", fetch_deshaw),
}


def fetch_site(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    site = SITES.get(key)
    if site is None:
        raise DiscoveryError(f"Unknown careers page '{key}'.")
    return site.fetch(key, terms)
