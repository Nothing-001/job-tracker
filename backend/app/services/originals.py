"""The company's own posting of a job that was found on somebody else's page.

Google for Jobs, which SerpApi and JSearch read, mostly lists a fresher's job by the page of a job blog or a small job board: of
226 such jobs on 28 Dec 2026, 26 linked to the company or its hiring platform. The page itself often has the link, and a few
lines of text instead of the description. So when you open such a job, or add it to your pipeline, the app reads that page once,
as it reads a link you import (robots.txt and the lists in blocked_sites.py hold), and looks for the way to the company
(job_pages.way_to_posting).

What it finds is the job's twin_url, as for a job from an alert email: Open and form filling go there, checks follow it to see
whether the job is still up, and the company's own description takes the place of the listing's."""

import logging
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from ..blocked_sites import never_read
from ..clock import utcnow
from ..job_pages import Link, host_of, posting_address, takes_applications, way_to_posting
from ..llm import LLM
from ..models import JobPosting, User
from ..textutil import html_links
from . import sources as S
from .closing import site_name
from .filters import listed_on
from .sources import DiscoveryError
from .texts import take

log = logging.getLogger("uvicorn.error")


_nothing_there: dict[int, datetime] = {}  # jobs whose page didn't lead anywhere, and when it was read
READ_AGAIN = timedelta(days=1)


def can_look(p: JobPosting) -> bool:
    """Whether a job's link leads to a page that only lists it, the company's own posting isn't known, and that page may be read
    to find the way there. One that led nowhere isn't read again the same day."""
    host = listed_on(p)
    if host is None or p.twin_url or p.closed_at or never_read(host):
        return False
    read = _nothing_there.get(p.id)
    return read is None or utcnow() - read > READ_AGAIN


def _own_posting(p: JobPosting) -> str | None:
    """Where the job's page leads: to the company by itself (a tracking link), or by a link on it."""
    at, body, encoding = S.safe_get(p.url or "", ("html",))
    if takes_applications(at, p.company):
        return posting_address(at) if urlsplit(at).path.strip("/") else None
    links = [Link(*found) for found in html_links(body.decode(encoding or "utf-8", errors="replace"))]
    found = way_to_posting(links, at, p.company, p.title)
    return posting_address(found) if found else None


def find(db: Session, user: User, p: JobPosting, llm: LLM | None = None, keep_review: bool = False) -> bool:
    """Look for the company's own posting now, and take its description. Returns whether it was found; a page that can't be read
    says nothing. If the AI had judged the job by what the listing said, it reviews it again (unless keep_review)."""
    if not can_look(p):
        return False
    try:
        own = _own_posting(p)
    except (DiscoveryError, httpx.HTTPError, *S.BAD_DATA) as e:
        log.info("Couldn't look for the company's own posting on %s: %s", host_of(p.url), e)
        own = None
    if own is None:
        _nothing_there[p.id] = utcnow()
        return False
    try:
        source = S.parse_source(own)
    except ValueError:
        source = "page"  # a careers site the app has no reader for: the job's own page
    p.twin_source, p.twin_url = source, own[:1000]
    db.commit()  # before its site is asked: nothing may wait for that unsaved
    try:
        said = S.describe(source if S.describable(source) else "page", own, None, site_name(S.kind_of(source), p.company))
    except (DiscoveryError, httpx.HTTPError, *S.BAD_DATA) as e:
        log.info("Found the company's own posting on %s, but couldn't read it: %s", host_of(own), e)
        said = {}
    if not said.get("description") and S.still_open(source, own) is False:
        # The listing outlived it: so did 10 of 19 on 28 Dec 2026. It's closed once its site says so again on another day.
        p.gone, p.checked_at = 1, utcnow()
        db.commit()
        return True
    take(db, user, p, said, llm, keep_review)
    return True
