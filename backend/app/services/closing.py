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

A site that can't be read (it failed, was cut short, or listed suspiciously little) shows nothing missing, but its
jobs aren't left unchecked: one unseen for three days is looked up on its own, and then needs two "not found"
answers. Two brakes keep a site's bad day from emptying your lists: a listing much smaller than the last good one
(under half) doesn't count as showing anything missing, and a check that would close more than half of one
source's open jobs closes none of them (it's reported as held). A job that's listed again, or that a lookup finds,
reopens; a job a check closed is looked up once more two days later, in case its site erred; your own "still
open" is never overruled, not even one you give while the check is asking. The report counts each platform's answers
(open, gone, unclear), so a lookup that has stopped working shows up as all unclear.

Lookups go where they can help. Only jobs you can see are looked up: a stored job your settings leave out waits until
it fits them again. And a site whose lookups all came back unclear is asked about one job a check until it answers.

Jobs from alert emails (LinkedIn and the like) are never looked up on those sites: the app finds the same job on the
company's own careers site (its twin), first among what that site listed, then by asking the site's own search for
the title, and follows the twin instead. LinkedIn, Naukri, Indeed and Glassdoor pages are never fetched. Any job can
also be marked closed by hand, which, unlike Dismiss, says nothing about whether you'd like it.
"""

import logging
import re
from collections import Counter
from collections.abc import Callable, Collection
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import get_settings
from ..models import JobPosting, User
from ..textutil import norm_company
from ..user_settings import preferences_of
from .fetching import SourceResult
from .filters import fits_settings
from .postings import dedupe_key, url_key
from .sources import (
    CHECKS,
    PLATFORMS,
    SEARCHABLE,
    DiscoveryError,
    RawPosting,
    blocked_host,
    find_by_title,
    lookup_resting,
    parse_source,
    still_open,
)
from .sources.oracle import oracle_site
from .sources.workday import workday_site

log = logging.getLogger("uvicorn.error")

# From each platform's listing kind (sources.PLATFORMS) and whether its jobs can be looked up one by one (CHECKS).
LISTED_AND_LOOKUP = tuple(k for k, p in PLATFORMS.items() if p.listing == "full" and k in CHECKS)
LISTED_ONLY = tuple(k for k, p in PLATFORMS.items() if p.listing == "full" and k not in CHECKS)
SEARCHED = tuple(k for k, p in PLATFORMS.items() if p.listing == "search" and k in CHECKS)  # only a lookup can say a job is gone
COMPANY_SITES = LISTED_AND_LOOKUP + LISTED_ONLY + SEARCHED  # where an alert job's twin can be found
LOOKUP_ONLY = ("himalayas", "page")  # looked up on a timer: their listings say nothing about what's gone
MISSES = 2  # listings in a row that didn't have a job before it's looked up
MISSES_ALONE = 3  # full listings without lookups: listings in a row that close a job
MISSES_UNCLEAR = 4  # full listings with lookups: listings in a row that close it even when lookups stay unclear
GONE_TWICE = 2  # searched sites and imported links: "not found" lookups in a row, on different checks
RECHECK = timedelta(hours=20)  # a job isn't looked up again sooner than this
STALE = timedelta(days=3)  # a job whose site couldn't be read is looked up once it's gone unseen this long
CONFIRM = timedelta(days=2)  # a job a check closed is looked up once more this long after, in case its site erred
TWIN_SEARCHES = 6  # alert jobs looked for on their company's own site per check
TWIN_RETRY = timedelta(days=3)  # and how long before the same job is looked for again
SHRINK = 0.5  # a listing under half the size of the last one can't show a job is missing
BRAKE = 0.5  # nor can one check close more than half of a source's open jobs (beyond a handful)
BRAKE_MIN = 5
PER_SITE = 6  # lookups per site (per Workday data centre) in one check
SITE_LIMITS = {"himalayas.app": 15}  # a job board holding many of your jobs, not one company's careers site
TOTAL = 40  # and in all
SILENT = 3  # lookups a site leaves unanswered in one check before it's asked about one job a check, until it answers
ACTIVE = ("new", "saved", "added")
_WD_CENTRE = re.compile(r"\.(wd\d{1,3})\.myworkday(?:jobs|site)\.com$")

Lookup = Callable[[str, str | None, str | None], bool | None]
Resting = Callable[[str, str | None], bool]
Finder = Callable[[str, str, str], list[RawPosting]]
ANSWER = {True: "open", False: "gone", None: "unclear"}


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


def _full_source(raw: RawPosting) -> str:
    """The source as a whole token: stored ones stop at 60 characters, and a Workday site name can run longer."""
    try:
        if _kind(raw.source) == "workday":
            return f"workday:{workday_site(raw.url or '').key}"
        if _kind(raw.source) == "oracle":
            return f"oracle:{oracle_site(raw.url or '').key}"
    except ValueError:
        pass
    return raw.source


def _followed(p: JobPosting) -> tuple[str, str | None, str | None] | None:
    """Where a job's state is read: its twin, the site an imported link is on, or its own source."""
    if p.twin_url and p.twin_source:
        return p.twin_source, p.twin_url, None
    if p.source == "manual":
        host = (urlsplit(p.url or "").hostname or "").lower()
        if not host or blocked_host(host):
            return None
        try:
            token = parse_source(p.url or "")
        except ValueError:
            token = "page"  # a careers site the app has no reader for: the job's own page
        return (token, p.url, None) if _kind(token) in CHECKS or _kind(token) in LISTED_ONLY else None
    return p.source, p.url, p.external_id


_BOARD = {"workday": "Workday site", "greenhouse": "Greenhouse board", "lever": "Lever board"}


def _where(kind: str, company: str | None) -> str:
    if kind == "himalayas":
        return "Himalayas"
    if kind == "page":
        return "Its page"
    return f"{company or 'The company'}'s {_BOARD.get(kind, 'careers site')}"


def check_now(p: JobPosting, lookup: Lookup | None = None, now: datetime | None = None) -> tuple[str, str | None]:
    """Your "still open?" on one job: what its own site answers right now ("open", "gone" or "unclear", and where it
    asked), or "unsupported" when there's nowhere to ask (an alert job with no twin yet, a site with no lookup).
    "open" counts as seeing the job and reopens one a check had closed. "gone" only reports: a check closes a job
    on answers from different days, or you do."""
    followed = _followed(p)
    if followed is None or _kind(followed[0]) not in CHECKS:
        return "unsupported", None
    src, url, eid = followed
    still = (lookup or still_open)(src, url, eid)
    if still is True:
        _open(p, now or utcnow())
    return ANSWER[still], _where(_kind(src), p.company)


@dataclass
class _Ask:
    """One job to look up on its own site."""

    p: JobPosting
    src: str
    url: str | None
    eid: str | None
    agreed: bool = False  # a complete listing already shows it missing
    confirm: bool = False  # a job a check closed, looked up once more


def _search_twins(db: Session, user: User, searchable: dict[str, str], listed: dict[str, set[str]], now: datetime,
                  finder: Finder, progress: Callable[[str, int, int], None] | None) -> int:
    """Alert jobs still without a twin: ask their company's own site to search for the title."""
    waiting = [p for p in db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(ACTIVE), JobPosting.closed_at.is_(None),
        JobPosting.twin_url.is_(None), or_(JobPosting.source.startswith("alert:"), JobPosting.source == "email"),
    )) if p.twin_url is None and norm_company(p.company) in searchable and norm_title(p.title)  # not matched just now
        and (p.checked_at is None or now - p.checked_at >= TWIN_RETRY)]
    waiting = sorted(waiting, key=lambda p: p.checked_at or datetime.min)[:TWIN_SEARCHES]
    if not waiting:
        return 0
    if progress:
        progress(f"Looking for {len(waiting)} alert jobs on their companies' own sites", 0, 1)

    def search(p: JobPosting) -> list[RawPosting] | None:
        try:
            return finder(searchable[norm_company(p.company)], p.company, p.title)
        except (DiscoveryError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
            return None

    with ThreadPoolExecutor(max_workers=min(4, len(waiting))) as pool:
        found = list(pool.map(search, waiting))
    twins = 0
    for p, raws in zip(waiting, found, strict=True):
        p.checked_at = now  # searched: the next search for it waits TWIN_RETRY
        if raws and (twin := _twin(p, raws)):
            p.twin_source, p.twin_url = twin.source[:60], (twin.url or "")[:1000]
            if uk := url_key(twin.url):
                listed.setdefault(twin.source, set()).add(uk)  # the company's site has it right now
            twins += 1
    return twins


def track(
    db: Session,
    user: User,
    results: list[tuple[SourceResult, list[RawPosting]]],
    progress: Callable[[str, int, int], None] | None = None,
    now: datetime | None = None,
    lookup: Lookup = still_open,
    previous: dict[str, int] | None = None,
    finder: Finder = find_by_title,
    resting: Resting = lookup_resting,
    silent: Collection[str] | None = None,
) -> dict:
    """After a check has read its sources: mark what's still listed, close what's gone, reopen what's back. Saving is
    the caller's; nothing is written to the database while sites are being asked.
    previous: how many jobs each source listed at its last good read (the report's counts), for the shrink brake.
    silent: the sites whose lookups got no clear answer last time (the report's silent)."""
    now = now or utcnow()
    previous = previous or {}
    silent = set(silent or ())
    prefs = preferences_of(db, user)
    listed: dict[str, set[str]] = {}  # source → the links and keys it listed this time
    counts: Counter = Counter()
    whole: dict[str, bool] = {}
    by_company: dict[str, list[RawPosting]] = {}  # company → what its own sites listed, to find twins in
    searchable: dict[str, str] = {}  # company → one of its sites that answered and can be searched by title
    attempted = {res.resolved or res.token for res, _ in results if not res.skipped}
    for res, raws in results:
        complete = res.ok and not res.note and bool(raws)
        for raw in raws:
            keys = listed.setdefault(raw.source, set())
            if uk := url_key(raw.url):
                keys.add(uk)
            keys.add(dedupe_key(raw.company, raw.title, raw.location, raw.url))
            counts[raw.source] += 1
            whole[raw.source] = whole.get(raw.source, True) and complete
            if raw.url and _kind(raw.source) in COMPANY_SITES:
                by_company.setdefault(norm_company(raw.company), []).append(raw)
                if res.ok and _kind(raw.source) in SEARCHABLE:
                    searchable.setdefault(norm_company(raw.company), _full_source(raw))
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
    twins += _search_twins(db, user, searchable, listed, now, finder, progress)

    reopened = 0
    active: Counter = Counter()  # open jobs per followed source, for the brake
    to_close: dict[str, list[JobPosting]] = {}
    asks: list[_Ask] = []
    sites: set[str] = set()  # every site an open job is on, so `silent` doesn't keep ones that no longer matter
    for p in db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(ACTIVE),
        or_(JobPosting.closed_at.is_(None), JobPosting.closed_by == "check"),
    )):
        followed = _followed(p)
        if followed is None:
            continue
        src, url, eid = followed
        kind = _kind(src)
        sites.add(_site(url, src))
        if not p.closed_at:
            active[src] += 1
        have = listed.get(src)
        if have is not None and (url_key(url) in have or (src == p.source and p.dedupe_key in have)):
            reopened += _open(p, now)
            continue
        if p.closed_at:  # closed by a check and not listed again: looked up once more, in case its site erred
            if kind in CHECKS and now - p.closed_at >= CONFIRM and (p.checked_at or p.closed_at) <= p.closed_at:
                asks.append(_Ask(p, src, url, eid, confirm=True))
            continue
        on_its_own = p.source == "manual" or kind in LOOKUP_ONLY
        if have is None and not on_its_own and src not in attempted:
            continue  # not one of this check's sources any more
        read = have is not None and usable.get(src, False)  # a complete listing this time, without the job
        if read:
            p.missed = (p.missed or 0) + 1
        if p.closed_by == "open":
            continue  # you said it's still open
        due = p.checked_at is None or now - p.checked_at >= RECHECK
        # its site couldn't be read (failed, cut short, or suspiciously small) and it's gone unseen for days
        stale = not read and now - (p.seen_at or p.fetched_at or now) >= STALE
        if kind in LISTED_ONLY:
            if read and p.missed >= MISSES_ALONE:
                to_close.setdefault(src, []).append(p)
        elif kind in LISTED_AND_LOOKUP and read:
            if p.missed >= MISSES_UNCLEAR:
                to_close.setdefault(src, []).append(p)
            elif p.missed >= MISSES and due:
                asks.append(_Ask(p, src, url, eid, agreed=True))
        elif kind in CHECKS and due and (on_its_own or stale or (read and p.missed >= MISSES)):
            asks.append(_Ask(p, src, url, eid))

    asks = [a for a in asks if a.p.status != "new" or fits_settings(a.p, prefs)]  # only jobs you can see
    picked: list[_Ask] = []
    per_site: Counter = Counter()
    waiting = 0  # lookups not made: their site is in a bot-check wait or a cool-down, and would refuse them unasked
    # open jobs before closed ones being confirmed; a second "not found" still to come first; then the oldest checked
    for a in sorted(asks, key=lambda a: (a.confirm, not a.p.gone, a.p.checked_at or datetime.min)):
        if resting(a.src, a.url):
            waiting += 1  # stays due: asked once its site is back, and its slot goes to a site that can answer
            continue
        site = _site(a.url, a.src)
        if len(picked) < TOTAL and per_site[site] < (1 if site in silent else SITE_LIMITS.get(site, PER_SITE)):
            per_site[site] += 1
            picked.append(a)
    tally: dict[str, Counter] = {}
    answered: set[str] = set()  # sites that gave a clear answer
    if picked:
        if progress:
            progress(f"Checking whether {len(picked)} jobs are still open", 0, 1)
        workers = max(1, min(4, get_settings().discovery_workers))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            answers = list(pool.map(lambda a: lookup(a.src, a.url, a.eid), picked))
        for a, still in zip(picked, answers, strict=True):
            p = a.p
            p.checked_at = now
            tally.setdefault(_kind(a.src), Counter())[ANSWER[still]] += 1
            if still is not None:
                answered.add(_site(a.url, a.src))
            if still is True:
                reopened += _open(p, now)
            elif still is False and not a.confirm:
                p.gone = (p.gone or 0) + 1
                # a full listing already agreed it's missing; otherwise it takes a second "not found" another day
                if a.agreed or p.gone >= GONE_TWICE:
                    to_close.setdefault(a.src, []).append(p)
    for kind, t in tally.items():
        if sum(t.values()) >= 5 and t["unclear"] == sum(t.values()):
            log.warning("Closed-job check: none of %d lookups on %s gave a clear answer; the site may be refusing "
                        "the app or have changed its API", sum(t.values()), kind)

    # What you said about a job while its site was being asked counts for more than the site's answer.
    yours = set(db.scalars(select(JobPosting.id).where(JobPosting.user_id == user.id,
                                                       JobPosting.closed_by.in_(("open", "you")))))
    closed = 0
    held = []
    for src, found_gone in to_close.items():
        jobs = [p for p in found_gone if p.id not in yours]
        if len(jobs) > max(BRAKE_MIN, BRAKE * active[src]):
            held.append(src)
            log.warning("Closed-job check: %s would close %d of its %d open jobs at once; held back this time",
                        src, len(jobs), active[src])
            continue
        for p in jobs:
            _close(p, now)
        closed += len(jobs)
    # a source that couldn't be read keeps its last good count, so the shrink brake still has something to go on
    kept = {s: n for s, n in previous.items() if s in attempted and s not in counts}
    unanswered = {s for s, n in per_site.items() if n >= SILENT} | (silent & sites)
    return {"closed": closed, "reopened": reopened, "looked_up": len(picked), "waiting": waiting, "twins": twins,
            "held": sorted(held), "suspect": suspect, "counts": {**kept, **counts}, "silent": sorted(unanswered - answered),
            "answers": {k: dict(t) for k, t in sorted(tally.items())}}
