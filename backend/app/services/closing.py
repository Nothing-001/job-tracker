"""Which stored jobs are still up: each check notices when a company takes a job down, and closes a job only when
independent signals agree.

- Sites that list every opening a company has (Greenhouse, Lever, Radancy) and whose jobs can be looked up one by
  one: missing from two listings in a row, and the job's own API or page says it's gone. Missing from four in a row
  closes it even when the lookups stay unclear.
- Full listings with no lookup (Ashby, Workable): missing from three listings in a row.
- Sites the app searches (Workday, Oracle, Eightfold, SmartRecruiters), whose results can leave an open job out:
  missing from two listings, then "not found" from two lookups on different checks.
- Jobs looked up on their own, whatever any listing shows: ones you imported from a link, or that Google lists by the
  company's own page (on a site the app reads, or any other careers page that states its jobs' details the way Google
  for Jobs reads them), and Himalayas'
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

Jobs from alert emails (LinkedIn and the like), and ones that Google lists by the page of a job board or a job blog, are never
looked up there: the app finds the same job on the company's own careers site (its twin), first among what that site listed,
then by asking the site's own search for the title, and follows the twin instead. Opening such a job can find it too
(originals.py). LinkedIn, Naukri, Indeed and Glassdoor pages are never fetched. Any job can also be marked closed by hand,
which, unlike Dismiss, says nothing about whether you'd like it.
"""

import logging
import re
from collections import Counter
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import get_settings
from ..job_pages import takes_applications
from ..models import JobPosting, User
from ..textutil import norm_company, norm_text
from ..user_settings import Preferences, preferences_of
from .fetching import SourceResult
from .filters import cities_in, fits_settings, listed_on, origin_of
from .postings import dedupe_key, url_key
from .sources import (
    BAD_DATA,
    CHECKS,
    PLATFORMS,
    SEARCHABLE,
    DiscoveryError,
    RawPosting,
    find_by_title,
    in_lanes,
    kind_of,
    lookup_resting,
    never_read,
    polite,
    site_of,
    still_open,
)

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

Lookup = Callable[[str, str | None, str | None], bool | None]
Resting = Callable[[str, str | None], bool]
Finder = Callable[[str, str, str], list[RawPosting]]
Progress = Callable[[str, int, int], None]
Results = list[tuple[SourceResult, list[RawPosting]]]
ANSWER = {True: "open", False: "gone", None: "unclear"}


def _site(url: str | None, source: str) -> str:
    """What a lookup counts against: the host, or for Workday the data centre its rate limits apply to."""
    host = urlsplit(url or "").hostname or source
    centre = polite.workday_centre(host)
    return f"workday-{centre}" if centre else host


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
    want = norm_text(p.title)
    if not want:
        return None
    # Where both name their cities and share none, it's the same title in another office.
    here = cities_in(p.location)
    raws = [r for r in raws if not here or not (there := cities_in(r.location)) or here & there]
    same = [r for r in raws if norm_text(r.title) == want]
    if not same and len(want.split()) >= 6:
        w = set(want.split())
        same = [r for r in raws if len(w & set(norm_text(r.title).split())) / len(w | set(norm_text(r.title).split())) >= 0.9]
    if len(same) > 1 and p.location:
        city = norm_text(p.location.split(",")[0])
        near = [r for r in same if city and city in norm_text(r.location)]
        same = near or same
    return same[0] if len(same) == 1 else None


def _by_link(p: JobPosting) -> bool:
    """Known by its link: a job you imported, or one that a search found on the company's own site."""
    return p.source == "manual" or (origin_of(p.source) == "boards" and takes_applications(p.url, p.company))


def where_to_ask(p: JobPosting) -> tuple[str, str | None, str | None] | None:
    """Where a job's state is read: its twin, the site its link is on, or its own source."""
    if p.twin_url and p.twin_source:
        return p.twin_source, p.twin_url, None
    if _by_link(p):
        host = (urlsplit(p.url or "").hostname or "").lower()
        if not host or never_read(host):
            return None
        token = site_of(p.url or "")
        return (token, p.url, None) if kind_of(token) in CHECKS or kind_of(token) in LISTED_ONLY else None
    return p.source, p.url, p.external_id


_BOARD = {"workday": "Workday site", "greenhouse": "Greenhouse board", "lever": "Lever board"}


def site_name(kind: str, company: str | None) -> str:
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
    followed = where_to_ask(p)
    if followed is None or kind_of(followed[0]) not in CHECKS:
        return "unsupported", None
    src, url, eid = followed
    still = (lookup or still_open)(src, url, eid)
    if still is True:
        _open(p, now or utcnow())
    return ANSWER[still], site_name(kind_of(src), p.company)


@dataclass
class _Ask:
    """One job to look up on its own site."""

    p: JobPosting
    src: str
    url: str | None
    eid: str | None
    agreed: bool = False  # a complete listing already shows it missing
    confirm: bool = False  # a job a check closed, looked up once more

    @property
    def site(self) -> str:
        return _site(self.url, self.src)

    @property
    def board(self) -> str:
        """What the brake counts it with: the jobs of its source, or for a page that's looked up by itself, of its site."""
        return self.site if self.src == "page" else self.src


# ------------------------------------------------------------------ what this check's sources listed
@dataclass
class _Listed:
    keys: dict[str, set[str]] = field(default_factory=dict)  # source → the links it listed, and the key of what has none
    numbers: dict[str, set[str]] = field(default_factory=dict)  # source that lists every opening → what it calls each
    counts: Counter[str] = field(default_factory=Counter)
    whole: dict[str, bool] = field(default_factory=dict)  # source → whether that was its complete listing
    attempted: set[str] = field(default_factory=set)
    by_company: dict[str, list[RawPosting]] = field(default_factory=dict)  # what its own sites listed, to find twins in
    searchable: dict[str, str] = field(default_factory=dict)  # company → one of its sites that can be searched by title
    suspect: list[str] = field(default_factory=list)  # sources that listed under half as many jobs as last time

    def has(self, p: JobPosting, src: str, url: str | None) -> bool:
        """By its link: another opening of the company can have the same title and place. A link found elsewhere can have another form than the
        list's, but the job's number is in it."""
        return (url_key(url) or p.dedupe_key) in self.keys.get(src, set()) or not _words(url).isdisjoint(self.numbers.get(src, set()))

    def shows_missing(self, src: str) -> bool:
        """Whether a job this source didn't list is missing from it: a complete listing, of a believable size."""
        return self.whole.get(src, False) and src not in self.suspect


def _words(url: str | None) -> set[str]:
    """What stands between the signs of a link, with its hyphens (an id can have them) and without."""
    whole = re.findall(r"[a-z0-9-]+", (url or "").lower())
    return {word for part in whole for word in (part, *part.split("-"))}


def _read_listings(results: Results, previous: dict[str, int]) -> _Listed:
    out = _Listed(attempted={res.resolved or res.token for res, _ in results if not res.skipped})
    for res, raws in results:
        complete = res.ok and not res.note and bool(raws)
        for raw in raws:
            out.keys.setdefault(raw.source, set()).add(url_key(raw.url) or dedupe_key(raw.company, raw.title, raw.location, None))
            out.counts[raw.source] += 1
            out.whole[raw.source] = out.whole.get(raw.source, True) and complete
            if raw.external_id and kind_of(raw.source) in LISTED_AND_LOOKUP + LISTED_ONLY:
                out.numbers.setdefault(raw.source, set()).add(str(raw.external_id).lower())
            if raw.url and kind_of(raw.source) in COMPANY_SITES:
                out.by_company.setdefault(norm_company(raw.company), []).append(raw)
                if res.ok and kind_of(raw.source) in SEARCHABLE:
                    out.searchable.setdefault(norm_company(raw.company), raw.source)
    out.suspect = sorted(s for s, n in out.counts.items() if previous.get(s, 0) >= 10 and n < previous[s] * SHRINK)
    for s in out.suspect:
        log.warning("Closed-job check: %s listed %d jobs, under half of the %d last time; not counting what's missing",
                    s, out.counts[s], previous[s])
    return out


# ------------------------------------------------------------------ jobs found elsewhere: the same job on the company's own site
def _without_twin(db: Session, user: User) -> list[JobPosting]:
    """Open jobs from alert emails, and from pages that only list them, that aren't matched to a job on their company's own site
    yet."""
    rows = db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(ACTIVE), JobPosting.closed_at.is_(None),
        JobPosting.twin_url.is_(None), or_(JobPosting.source.startswith("alert:"), JobPosting.source.not_like("%:%")),
    ))
    # One matched a moment ago isn't saved yet.
    return [p for p in rows if p.twin_url is None and (origin_of(p.source) == "alerts" or listed_on(p))]


def _match_twins(db: Session, user: User, seen: _Listed, now: datetime, finder: Finder, progress: Progress | None) -> int:
    """Match alert jobs to what their company's sites listed, then ask those sites to search for the rest. Returns how
    many were matched."""
    twins = 0
    for p in _without_twin(db, user):
        if twin := _twin(p, seen.by_company.get(norm_company(p.company), [])):
            _follow(p, twin)
            twins += 1
    waiting = [p for p in _without_twin(db, user) if norm_company(p.company) in seen.searchable and norm_text(p.title)
               and (p.checked_at is None or now - p.checked_at >= TWIN_RETRY)]
    waiting = sorted(waiting, key=lambda p: p.checked_at or datetime.min)[:TWIN_SEARCHES]
    if not waiting:
        return twins
    if progress:
        progress(f"Looking for {len(waiting)} alert jobs on their companies' own sites", 0, 1)

    def search(p: JobPosting) -> list[RawPosting] | None:
        try:
            return finder(seen.searchable[norm_company(p.company)], p.company, p.title)
        except (DiscoveryError, httpx.HTTPError, *BAD_DATA):
            return None

    found = in_lanes(waiting, lambda p: seen.searchable[norm_company(p.company)], search, get_settings().discovery_workers)
    for p, raws in zip(waiting, found, strict=True):
        p.checked_at = now  # searched: the next search for it waits TWIN_RETRY
        if raws and (twin := _twin(p, raws)):
            _follow(p, twin)
            if uk := url_key(twin.url):
                seen.keys.setdefault(twin.source, set()).add(uk)  # the company's site has it right now
            twins += 1
    return twins


def _follow(p: JobPosting, twin: RawPosting) -> None:
    p.twin_source, p.twin_url = twin.source, (twin.url or "")[:1000]


# ------------------------------------------------------------------ the rules for one job
def _judge(p: JobPosting, ask: _Ask, seen: _Listed, now: datetime) -> _Ask | Literal["close"] | None:
    """What this check says about a job its site didn't list: close it, ask its site (`ask`), or neither. Counts the
    listings in a row that didn't have it."""
    kind = kind_of(ask.src)
    if p.closed_at:  # closed by a check: looked up once more, in case its site erred
        ask.confirm = True
        due = now - p.closed_at >= CONFIRM and (p.checked_at or p.closed_at) <= p.closed_at
        return ask if kind in CHECKS and due else None
    elsewhere = ask.src not in seen.keys and ask.src not in seen.attempted
    # Its twin can be on a site that isn't one of yours: found through a page that lists the job (originals.py).
    on_its_own = _by_link(p) or kind in LOOKUP_ONLY or (elsewhere and p.twin_url is not None)
    if elsewhere and not on_its_own:
        return None  # not one of this check's sources any more
    missing = seen.shows_missing(ask.src)
    if missing:
        p.missed = (p.missed or 0) + 1
    if p.closed_by == "open":
        return None  # you said it's still open
    due = p.checked_at is None or now - p.checked_at >= RECHECK
    if kind in LISTED_ONLY:
        return "close" if missing and p.missed >= MISSES_ALONE else None
    if kind in LISTED_AND_LOOKUP and missing:
        if p.missed >= MISSES_UNCLEAR:
            return "close"
        ask.agreed = True
        return ask if p.missed >= MISSES and due else None
    # its site couldn't be read (failed, cut short, or suspiciously small) and it's gone unseen for days
    stale = not missing and now - (p.seen_at or p.fetched_at or now) >= STALE
    return ask if kind in CHECKS and due and (on_its_own or stale or (missing and p.missed >= MISSES)) else None


# ------------------------------------------------------------------ one check, step by step
@dataclass
class _Tracker:
    """What one check found out about your stored jobs, gathered step by step."""

    db: Session
    user: User
    prefs: Preferences
    now: datetime
    seen: _Listed
    silent: set[str]  # sites whose lookups got no clear answer last time
    reopened: int = 0
    closed: int = 0
    waiting: int = 0  # lookups not made: their site is in a bot-check wait or a cool-down, and would refuse them unasked
    active: Counter[str] = field(default_factory=Counter)  # open jobs per followed source, for the brake
    to_close: dict[str, list[JobPosting]] = field(default_factory=dict)
    held: list[str] = field(default_factory=list)
    sites: set[str] = field(default_factory=set)  # every site an open job is on
    per_site: Counter[str] = field(default_factory=Counter)  # lookups made
    answered: set[str] = field(default_factory=set)  # sites that gave a clear answer
    tally: dict[str, Counter[str]] = field(default_factory=dict)  # each platform's answers

    def compare(self) -> list[_Ask]:
        """Every open job, and every one a check closed, against what the sites listed. Returns the ones to look up."""
        asks: list[_Ask] = []
        for p in self.db.scalars(select(JobPosting).where(
            JobPosting.user_id == self.user.id, JobPosting.status.in_(ACTIVE),
            or_(JobPosting.closed_at.is_(None), JobPosting.closed_by == "check"),
        )):
            followed = where_to_ask(p)
            if followed is None:
                continue
            ask = _Ask(p, *followed)
            self.sites.add(ask.site)
            if not p.closed_at:
                self.active[ask.board] += 1
            if self.seen.has(p, ask.src, ask.url):
                self.reopened += _open(p, self.now)
                continue
            verdict = _judge(p, ask, self.seen, self.now)
            if verdict == "close":
                self.to_close.setdefault(ask.board, []).append(p)
            elif verdict is not None:
                asks.append(verdict)
        return asks

    def pick(self, asks: list[_Ask], resting: Resting) -> list[_Ask]:
        """The lookups worth making this time: open jobs before closed ones being confirmed, ones with a "not found"
        already, then the oldest checked."""
        picked: list[_Ask] = []
        for a in sorted(asks, key=lambda a: (a.confirm, not a.p.gone, a.p.checked_at or datetime.min)):
            if a.p.status == "new" and not fits_settings(a.p, self.prefs):
                continue  # only jobs you can see
            if resting(a.src, a.url):
                self.waiting += 1  # stays due: asked once its site is back, and its slot goes to a site that can answer
                continue
            most = 1 if a.site in self.silent else SITE_LIMITS.get(a.site, PER_SITE)
            if len(picked) < TOTAL and self.per_site[a.site] < most:
                self.per_site[a.site] += 1
                picked.append(a)
        return picked

    def look_up(self, picked: list[_Ask], lookup: Lookup) -> None:
        answers = in_lanes(picked, lambda a: a.src, lambda a: lookup(a.src, a.url, a.eid), get_settings().discovery_workers)
        for a, still in zip(picked, answers, strict=True):
            a.p.checked_at = self.now
            self.tally.setdefault(kind_of(a.src), Counter())[ANSWER[still]] += 1
            if still is not None:
                self.answered.add(a.site)
            if still is True:
                self.reopened += _open(a.p, self.now)
            elif still is False and not a.confirm:
                a.p.gone = (a.p.gone or 0) + 1
                # a full listing already agreed it's missing; otherwise it takes a second "not found" another day
                if a.agreed or a.p.gone >= GONE_TWICE:
                    self.to_close.setdefault(a.board, []).append(a.p)
        for kind, t in self.tally.items():
            if t.total() >= 5 and t["unclear"] == t.total():
                log.warning("Closed-job check: none of %d lookups on %s gave a clear answer; the site may be refusing "
                            "the app or have changed its API", t.total(), kind)

    def close(self) -> None:
        # What you said about a job while its site was being asked counts for more than the site's answer.
        yours = set(self.db.scalars(select(JobPosting.id).where(JobPosting.user_id == self.user.id,
                                                                JobPosting.closed_by.in_(("open", "you")))))
        for src, found_gone in self.to_close.items():
            jobs = [p for p in found_gone if p.id not in yours]
            if len(jobs) > max(BRAKE_MIN, BRAKE * self.active[src]):
                self.held.append(src)
                log.warning("Closed-job check: %s would close %d of its %d open jobs at once; held back this time",
                            src, len(jobs), self.active[src])
                continue
            for p in jobs:
                _close(p, self.now)
            self.closed += len(jobs)

    def still_silent(self) -> list[str]:
        """Sites to ask about one job a check until they answer. One with no open jobs left is forgotten."""
        unanswered = {s for s, n in self.per_site.items() if n >= SILENT} | (self.silent & self.sites)
        return sorted(unanswered - self.answered)


def track(
    db: Session,
    user: User,
    results: Results,
    progress: Progress | None = None,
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
    now, previous = now or utcnow(), previous or {}
    prefs = preferences_of(db, user)
    seen = _read_listings(results, previous)
    twins = _match_twins(db, user, seen, now, finder, progress)
    t = _Tracker(db, user, prefs, now, seen, set(silent or ()))
    picked = t.pick(t.compare(), resting)
    if picked:
        if progress:
            progress(f"Checking whether {len(picked)} jobs are still open", 0, 1)
        t.look_up(picked, lookup)
    t.close()
    # a source that couldn't be read keeps its last good count, so the shrink brake still has something to go on
    kept = {s: n for s, n in previous.items() if s in seen.attempted and s not in seen.counts}
    return {"closed": t.closed, "reopened": t.reopened, "looked_up": len(picked), "waiting": t.waiting, "twins": twins,
            "held": sorted(t.held), "suspect": seen.suspect, "counts": {**kept, **seen.counts}, "silent": t.still_silent(),
            "answers": {kind: dict(n) for kind, n in sorted(t.tally.items())}}
