"""The company's own posting of a job that was found on somebody else's page.

Google for Jobs, which SerpApi and JSearch read, mostly lists a fresher's job by the page of a job blog or a small job board: of
226 such jobs on 28 Dec 2026, 26 linked to the company or its hiring platform. The page itself often has the link, and a few
lines of text instead of the description. So the app reads that page once, as it reads a link you import (robots.txt and the
lists in blocked_sites.py hold), and looks for the way to the company (job_pages.way_to_posting): when you open such a job or add
it to your pipeline, and by itself at every check, a few at a time, on the blogs whose terms don't forbid it
(blocked_sites.MAY_READ).

What it finds is the job's twin_url, as for a job from an alert email: Open and form filling go there, checks follow it to see
whether the job is still up, and the company's own description takes the place of the listing's."""

import logging
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from ..blocked_sites import may_read, never_read
from ..clock import utcnow
from ..config import get_settings
from ..job_pages import Link, host_of, posting_address, takes_applications, way_to_posting
from ..llm import LLM
from ..models import JobPosting, User
from ..textutil import html_links
from ..user_settings import Preferences
from . import sources as S
from .closing import site_name
from .filters import listed_on
from .listing import on_tab
from .matching import Progress, forget_review, worth_keeping
from .postings import score
from .same import copies_of
from .sources import DiscoveryError
from .texts import put_in, take

log = logging.getLogger("uvicorn.error")

READ_AGAIN = timedelta(days=1)  # a page that led nowhere, when you open the job again
TRY_AGAIN = timedelta(days=3)  # and when a check does: that night the network may have been away
PER_CHECK, PER_SITE = 10, 4  # pages a check reads by itself
_UNREADABLE = (DiscoveryError, httpx.HTTPError, httpx.InvalidURL, *S.BAD_DATA)


def can_look(p: JobPosting) -> bool:
    """Whether a job's link leads to a page that only lists it, the company's own posting isn't known, and that page may be read
    to find the way there. One that led nowhere isn't read again the same day, and one made from a template leads nowhere."""
    host = listed_on(p)
    if host is None or p.twin_url or p.closed_at or p.same_text or never_read(host):
        return False
    return p.page_read_at is None or utcnow() - p.page_read_at > READ_AGAIN


# ------------------------------------------------------------------ what a page leads to
@dataclass(frozen=True)
class Found:
    """The company's own posting, and what its site says about it: nothing, when it can't be read."""

    source: str
    url: str
    said: S.Details
    gone: bool


def _own_posting(p: JobPosting) -> str | None:
    """Where the job's page leads: to the company by itself (a tracking link), or by a link on it."""
    at, body, encoding = S.safe_get(p.url or "", ("html",))
    if takes_applications(at, p.company):
        return posting_address(at) if urlsplit(at).path.strip("/") else None
    links = [Link(*found) for found in html_links(body.decode(encoding or "utf-8", errors="replace"))]
    found = way_to_posting(links, at, p.company, p.title)
    return posting_address(found) if found else None


def _look(p: JobPosting) -> Found | None:
    """What the job's page leads to. None when that's nowhere, or it can't be read. It only asks sites and stores nothing, so
    several can run side by side."""
    try:
        own = _own_posting(p)
    except _UNREADABLE as e:
        log.info("Couldn't look for the company's own posting on %s: %s", host_of(p.url), e)
        return None
    if own is None:
        return None
    source = S.site_of(own)
    try:
        said = S.describe(source if S.describable(source) else "page", own, None, site_name(S.kind_of(source), p.company))
    except _UNREADABLE as e:
        log.info("Found the company's own posting on %s, but couldn't read it: %s", host_of(own), e)
        said = {}
    return Found(source, own[:1000], said, gone=not said.get("description") and S.still_open(source, own) is False)


def _look_anyway(p: JobPosting) -> Found | None:
    """The same in a check, which goes on without a page that nobody thought of: it's somebody else's HTML."""
    try:
        return _look(p)
    except Exception:
        log.exception("A check couldn't read the page that lists job %s", p.id)
        return None


def _note(p: JobPosting, found: Found | None) -> None:
    now = utcnow()
    p.page_read_at = now
    if found:
        p.twin_source, p.twin_url = found.source, found.url
    if found and found.gone:
        # The listing outlived it: so did 10 of 19 on 28 Dec 2026. It's closed once its site says so again on another day.
        p.gone, p.checked_at = 1, now


# ------------------------------------------------------------------ when you open a job, and in a check
def find(db: Session, user: User, p: JobPosting, llm: LLM | None = None, keep_review: bool = False) -> bool:
    """Look for the company's own posting now, and take its description. Returns whether it was found; a page that can't be read
    says nothing. If the AI had judged the job by what the listing said, it reviews it again (unless keep_review)."""
    if not can_look(p):
        return False
    found = _look(p)
    _note(p, found)
    db.commit()
    if found and not found.gone:
        take(db, user, p, found.said, llm, keep_review)
    return found is not None


def _a_check_may_read(p: JobPosting) -> bool:
    due = p.page_read_at is None or utcnow() - p.page_read_at > TRY_AGAIN
    return due and may_read(listed_on(p)) and can_look(p) and not S.polite.resting(urlsplit(p.url or "").hostname or "")


def _for_a_check(db: Session, user: User, prefs: Preferences) -> list[JobPosting]:
    """The listings whose page a check reads next: of jobs you saved, then of the best matches, and those it has read before last.
    When a job's own page can't be read, that of another listing of it can lead to the company as well."""
    jobs = [p for tab in ("saved", "new") for p, _ in on_tab(db, user, prefs, tab).rows if not p.twin_url and not p.closed_at]
    others = copies_of(db, jobs)
    first = [next((x for x in (p, *others[p.id]) if _a_check_may_read(x)), None) for p in jobs]
    picked: list[JobPosting] = []
    at: Counter[str] = Counter()
    for x in sorted((x for x in first if x), key=lambda x: x.page_read_at is not None):
        at[host_of(x.url)] += 1
        if at[host_of(x.url)] <= PER_SITE:
            picked.append(x)
    return picked[:PER_CHECK]


def look_for_some(db: Session, user: User, prefs: Preferences, progress: Progress) -> dict[str, int]:
    """In a check: read some of those pages by itself, so that a job that's gone leaves your list without your opening it. Returns
    how many were read, led to the company, and of those are gone. Saving is the caller's; nothing is written while sites
    are being asked."""
    picked = _for_a_check(db, user, prefs)
    if picked:
        progress(f"Looking for {len(picked)} jobs on their companies' own sites", 0, len(picked))
    found = S.in_lanes(picked, lambda p: host_of(p.url), _look_anyway, get_settings().discovery_workers)
    better: list[JobPosting] = []
    for p, f in zip(picked, found, strict=True):
        _note(p, f)
        if f and put_in(p, f.said):
            better.append(p)
            if worth_keeping(p.ai_score, prefs):
                p.ai_basis = None  # the AI reads it again when its turn comes (matching._worth_more); until then its review counts
            else:
                forget_review(p)
    if better:
        score(db, user, prefs, better)
    return {"read": len(picked), "found": sum(f is not None for f in found), "gone": sum(f is not None and f.gone for f in found)}
