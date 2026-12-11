"""Which stored jobs are still up: each check notices when a company takes a job down, and closes a job only when
independent signals agree.

- Sites that list every opening a company has (Greenhouse, Lever, Radancy) and whose jobs can be looked up one by
  one: missing from two listings in a row, and the job's own API or page says it's gone. Missing from four in a row
  closes it even when the lookups stay unclear.
- Full listings with no lookup (Ashby, Workable): missing from three listings in a row.
- Sites the app searches (Workday, Oracle, Eightfold, SmartRecruiters), whose results can leave an open job out:
  missing from two listings, then "not found" from two lookups on different checks.
- Jobs looked up on their own, whatever any listing shows: ones you imported from a link (on a site the app reads,
  or any other careers page that states its jobs' details the way Google for Jobs reads them) and Himalayas'
  remote jobs, whose search results change daily: two "not found" lookups on different checks.

Two brakes keep a site's bad day from emptying your lists: a listing much smaller than the last one (under half)
doesn't count as showing anything missing, and a check that would close more than half of one source's open jobs
closes none of them (it's reported as held). A job that's listed again, or that a lookup finds, reopens; your own
"still open" is never overruled.

Jobs from alert emails (LinkedIn and the like) are never looked up on those sites: the app finds the same job on the
company's own careers site when it reads that site (its twin) and follows the twin instead. LinkedIn, Naukri, Indeed
and Glassdoor pages are never fetched, imported or not. Any job can also be marked closed by hand, which, unlike
Dismiss, says nothing about whether you'd like it.
"""

import logging
import re
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import JobPosting, User, utcnow
from ..textutil import norm_company
from .discovery import SourceResult, _url_key, dedupe_key
from .sources import CHECKS, NO_FETCH, RawPosting, parse_source, still_open

log = logging.getLogger("uvicorn.error")

LISTED_AND_LOOKUP = ("greenhouse", "lever", "radancy")  # full listings whose jobs can also be looked up one by one
LISTED_ONLY = ("ashby", "workable")  # full listings, no lookup
SEARCHED = ("workday", "oracle", "eightfold", "smartrecruiters")  # only a lookup can say a job is gone
COMPANY_SITES = LISTED_AND_LOOKUP + LISTED_ONLY + SEARCHED  # where an alert job's twin can be found
LOOKUP_ONLY = ("himalayas", "page")  # looked up on a timer: their listings say nothing about what's gone
MISSES = 2  # listings in a row that didn't have a job before it's looked up
MISSES_ALONE = 3  # full listings without lookups: listings in a row that close a job
MISSES_UNCLEAR = 4  # full listings with lookups: listings in a row that close it even when lookups stay unclear
GONE_TWICE = 2  # searched sites and imported links: "not found" lookups in a row, on different checks
RECHECK = timedelta(hours=20)  # a job isn't looked up again sooner than this
SHRINK = 0.5  # a listing under half the size of the last one can't show a job is missing
BRAKE = 0.5  # nor can one check close more than half of a source's open jobs (beyond a handful)
BRAKE_MIN = 5
PER_SITE = 6  # lookups per site (per Workday data centre) in one check
SITE_LIMITS = {"himalayas.app": 15}  # a job board holding many of your jobs, not one company's careers site
TOTAL = 40  # and in all
ACTIVE = ("new", "saved", "added")
_WD_CENTRE = re.compile(r"\.(wd\d{1,3})\.myworkday(?:jobs|site)\.com$")

Lookup = Callable[[str, str | None, str | None], bool | None]


def norm_title(title: str | None) -> str:
    return " ".join(re.findall(r"[a-z0-9+#]+", (title or "").lower()))


def _kind(source: str) -> str:
    return source.split(":", 1)[0]


def _site(url: str | None, source: str) -> str:
    """What a lookup counts against: the host, or for Workday the data centre its rate limits apply to."""
    host = urlsplit(url or "").hostname or source
    m = _WD_CENTRE.search(host)
    return f"workday-{m.group(1)}" if m else host


def _close(p: JobPosting, now: datetime, by: str = "check") -> None:
    p.closed_at, p.closed_by = now, by


def _open(p: JobPosting, now: datetime) -> bool:
    """Found open: returns True when this reopens a job a check had closed."""
    p.seen_at, p.missed, p.gone = now, 0, 0
    if p.closed_at and p.closed_by == "check":
        p.closed_at = p.closed_by = None
        return True
    return False


def set_closed(p: JobPosting, closed: bool, now: datetime | None = None) -> None:
    """Your own say: closed, or still open (then checks don't close it again)."""
    if closed:
        _close(p, now or utcnow(), "you")
    else:
        p.closed_at, p.closed_by, p.missed, p.gone = None, "open", 0, 0


def _twin(p: JobPosting, raws: list[RawPosting]) -> RawPosting | None:
    """The same job on the company's own site: the same title (or nearly, for a long one), and when several
    match, the one in the same city. Ambiguous means none."""
    want = norm_title(p.title)
    if not want:
        return None
    same = [r for r in raws if norm_title(r.title) == want]
    if not same and len(want.split()) >= 6:
        w = set(want.split())
        same = [r for r in raws if len(w & set(norm_title(r.title).split())) / len(w | set(norm_title(r.title).split())) >= 0.9]
    if len(same) > 1 and p.location:
        city = norm_title(p.location.split(",")[0])
        near = [r for r in same if city and city in norm_title(r.location)]
        same = near or same
    return same[0] if len(same) == 1 else None


def _followed(p: JobPosting) -> tuple[str, str | None, str | None] | None:
    """Where a job's state is read: its twin, the site an imported link is on, or its own source."""
    if p.twin_url and p.twin_source:
        return p.twin_source, p.twin_url, None
    if p.source == "manual":
        host = (urlsplit(p.url or "").hostname or "").lower()
        if not host or any(host == d or host.endswith("." + d) for d in NO_FETCH):
            return None
        try:
            token = parse_source(p.url or "")
        except ValueError:
            token = "page"  # a careers site the app has no reader for: the job's own page
        return (token, p.url, None) if _kind(token) in CHECKS or _kind(token) in LISTED_ONLY else None
    return p.source, p.url, p.external_id


def track(
    db: Session,
    user: User,
    results: list[tuple[SourceResult, list[RawPosting]]],
    progress: Callable[[str, int, int], None] | None = None,
    now: datetime | None = None,
    lookup: Lookup = still_open,
    previous: dict[str, int] | None = None,
) -> dict:
    """After a check has read its sources: mark what's still listed, close what's gone, reopen what's back.
    previous: how many jobs each source listed last time (the report's counts), for the shrink brake."""
    now = now or utcnow()
    previous = previous or {}
    listed: dict[str, set[str]] = {}  # source → the links and keys it listed this time
    counts: Counter = Counter()
    whole: dict[str, bool] = {}
    by_company: dict[str, list[RawPosting]] = {}  # company → what its own sites listed, to find twins in
    for res, raws in results:
        complete = res.ok and not res.note and bool(raws)
        for raw in raws:
            keys = listed.setdefault(raw.source, set())
            if uk := _url_key(raw.url):
                keys.add(uk)
            keys.add(dedupe_key(raw.company, raw.title, raw.location, raw.url))
            counts[raw.source] += 1
            whole[raw.source] = whole.get(raw.source, True) and complete
            if raw.url and _kind(raw.source) in COMPANY_SITES:
                by_company.setdefault(norm_company(raw.company), []).append(raw)
    suspect = sorted(s for s, n in counts.items() if previous.get(s, 0) >= 10 and n < previous[s] * SHRINK)
    usable = {s: ok and s not in suspect for s, ok in whole.items()}
    for s in suspect:
        log.warning("Closed-job check: %s listed %d jobs, under half of the %d last time; not counting what's missing",
                    s, counts[s], previous[s])

    twins = 0
    for p in db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(ACTIVE), JobPosting.closed_at.is_(None),
        JobPosting.twin_url.is_(None), or_(JobPosting.source.startswith("alert:"), JobPosting.source == "email"),
    )):
        if twin := _twin(p, by_company.get(norm_company(p.company), [])):
            p.twin_source, p.twin_url = twin.source[:60], (twin.url or "")[:1000]
            twins += 1

    reopened = 0
    active: Counter = Counter()  # open jobs per followed source, for the brake
    to_close: dict[str, list[JobPosting]] = {}
    lookups: list[tuple[JobPosting, str, str | None, str | None, bool]] = []  # ..., whether a full listing agreed
    for p in db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(ACTIVE),
        or_(JobPosting.closed_at.is_(None), JobPosting.closed_by == "check"),
    )):
        followed = _followed(p)
        if followed is None:
            continue
        src, url, eid = followed
        if not p.closed_at:
            active[src] += 1
        have = listed.get(src)
        if have is not None and (_url_key(url) in have or (src == p.source and p.dedupe_key in have)):
            reopened += _open(p, now)
            continue
        if p.closed_at:
            continue  # closed by a check and not listed again
        kind = _kind(src)
        on_its_own = p.source == "manual" or kind in LOOKUP_ONLY
        if have is None and not on_its_own:
            continue  # not read this time: it failed, or it's no longer one of your sources
        if have is not None and usable.get(src):
            p.missed = (p.missed or 0) + 1
        if p.closed_by == "open":
            continue  # you said it's still open
        due = p.checked_at is None or now - p.checked_at >= RECHECK
        if kind in LISTED_ONLY:
            if p.missed >= MISSES_ALONE:
                to_close.setdefault(src, []).append(p)
        elif kind in LISTED_AND_LOOKUP and have is not None:
            if p.missed >= MISSES_UNCLEAR:
                to_close.setdefault(src, []).append(p)
            elif p.missed >= MISSES and due and usable.get(src):
                lookups.append((p, src, url, eid, True))
        elif kind in CHECKS and due and (on_its_own or p.missed >= MISSES):
            lookups.append((p, src, url, eid, False))

    picked: list[tuple[JobPosting, str, str | None, str | None, bool]] = []
    per_site: Counter = Counter()
    # a second "not found" still to confirm comes first, then the jobs left unchecked longest
    for item in sorted(lookups, key=lambda x: (not x[0].gone, x[0].checked_at or datetime.min)):
        site = _site(item[2], item[1])
        if len(picked) < TOTAL and per_site[site] < SITE_LIMITS.get(site, PER_SITE):
            per_site[site] += 1
            picked.append(item)
    if picked:
        if progress:
            progress(f"Checking whether {len(picked)} jobs are still open", 0, 1)
        workers = max(1, min(4, get_settings().discovery_workers))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            answers = list(pool.map(lambda x: lookup(x[1], x[2], x[3]), picked))
        for (p, src, _, _, agreed), still in zip(picked, answers, strict=True):
            p.checked_at = now
            if still is True:
                reopened += _open(p, now)
            elif still is False:
                p.gone = (p.gone or 0) + 1
                # a full listing already agreed it's missing; otherwise it takes a second "not found" another day
                if agreed or p.gone >= GONE_TWICE:
                    to_close.setdefault(src, []).append(p)

    closed = 0
    held = []
    for src, jobs in to_close.items():
        if len(jobs) > max(BRAKE_MIN, BRAKE * active[src]):
            held.append(src)
            log.warning("Closed-job check: %s would close %d of its %d open jobs at once; held back this time",
                        src, len(jobs), active[src])
            continue
        for p in jobs:
            _close(p, now)
        closed += len(jobs)
    return {"closed": closed, "reopened": reopened, "looked_up": len(picked), "twins": twins,
            "held": sorted(held), "suspect": suspect, "counts": dict(counts)}
