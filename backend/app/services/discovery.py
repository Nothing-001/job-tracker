"""Job discovery: one check gathers openings from every source you've chosen, keeps the ones that fit your
preferences, scores them against your resume, and records how each source did.

A check, step by step (_run):
  1. read every source in parallel                         fetching.fetch_all
  2. drop postings that don't fit, and ones already stored  filters.filter_reason, postings.PostingIndex
     (a stored job found again notes the source in also_on)
  3. fetch full descriptions for the ones that survive      fetching.read_descriptions
  4. store the new ones and score them                      postings.store, postings.score
     (a job put up again after it closed is linked to the earlier posting: repost_of)
  5. mark jobs that were taken down (or are back)           closing.track
  6. have the AI review the most promising                  matching.ai_rerank
  7. expire old unseen postings and save the report the Sources tab shows
  8. add each source's outcome to its counts for the source registry  registry.record_checks

It saves as it goes, after 4 and 5 and after each batch of reviews in 6. SQLite lets one connection write at a time,
so nothing may be left unsaved while a site or the AI is being asked: whatever you save meanwhile would have to wait
for the check, and fail after 30 seconds.

This module also runs checks and AI reviews in the background (the "Check now" and "Review now" buttons) and
reports their progress. The curated employer list is in catalog.py; the readers for each site in sources/.
"""

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..clock import utcnow
from ..config import get_settings
from ..llm import LLM
from ..models import JobPosting, User
from ..user_settings import Preferences, get_user_settings, preferences_of
from . import closing, postings
from . import sources as S
from .fetching import Fetched, SourceResult, fetch_all, plan_sources, read_descriptions, remember_boards, search_terms
from .filters import COMPANY_KINDS, EXPIRE_DAYS, LAST_CONFIRMED, company_source, filter_reason, location_ok
from .matching import Progress, ai_rerank
from .registry import record_checks
from .sources import DiscoveryError, RawPosting

log = logging.getLogger("uvicorn.error")

Candidates = list[tuple[SourceResult, RawPosting]]


@dataclass
class DiscoveryResult:
    fetched: int
    added: int
    ai_scored: int
    errors: list[str]
    sources: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    new_ids: list[int] = field(default_factory=list)  # postings this check added

    def as_dict(self) -> dict:
        return asdict(self)


class DiscoveryBusy(RuntimeError):
    pass


# ------------------------------------------------------------------ one check
def _company_first(item: tuple[SourceResult, list[RawPosting]]) -> int:
    """Company boards before search APIs: when both list a job, keep the copy that links to the application."""
    return 0 if item[0].token.split(":", 1)[0] in COMPANY_KINDS + ("auto",) else 1


def _candidates(prefs: Preferences, results: Fetched, ix: postings.PostingIndex, db: Session) -> Candidates:
    """Step 2: postings that fit your search and aren't stored yet (by link or by company, title and place). A job
    seen again only notes the source and takes the pay its listing now states."""
    out: Candidates = []
    for res, raws in results:
        for raw in raws:
            why = filter_reason(raw, prefs, company_source(raw.source))
            if why:
                res.drop(why)
                continue
            key = postings.dedupe_key(raw.company, raw.title, raw.location, raw.url)
            if ix.known(raw, key):
                ix.seen_again(db, raw, key)
                continue
            ix.claim(raw, key)
            out.append((res, raw))
    return out


def _store_new(db: Session, user: User, prefs: Preferences, candidates: Candidates,
               ix: postings.PostingIndex) -> list[JobPosting]:
    """Step 4: store the candidates, now with full details. A description can reveal a job is elsewhere, or the
    same as one stored under a slightly different listing."""
    new: list[JobPosting] = []
    stored: set[str] = set()
    for res, raw in candidates:
        if not raw.location and raw.india_checked:
            raw.location = "India"  # the site filtered to India but names no city ("3 Locations")
        if not location_ok(raw.location, prefs, raw.india_checked):
            res.drop("location")  # the details call showed it's somewhere else
            continue
        key = postings.dedupe_key(raw.company, raw.title, raw.location, raw.url)
        if ix.find(raw, key) is not None:  # its full location made it match a stored job
            ix.seen_again(db, raw, key)
            continue
        if key in stored:  # two listings that turned out to be the same job
            continue
        stored.add(key)
        new.append(postings.store(db, user, raw, key, ix))
        res.kept += 1
    postings.save_sightings(db, ix)
    postings.score(db, user, prefs, new)
    db.flush()
    return new


def _expire_stale(db: Session, user: User) -> None:
    """Step 7: new postings no check has confirmed for EXPIRE_DAYS drop off the New list (filters.last_confirmed:
    a job its site still lists stays, however long ago it was first found)."""
    for old in db.scalars(
        select(JobPosting).where(
            JobPosting.user_id == user.id, JobPosting.status == "new",
            utcnow() - timedelta(days=EXPIRE_DAYS) > LAST_CONFIRMED,
        )
    ):
        old.status = "expired"


def _run(db: Session, user: User, llm: LLM | None, progress: Progress) -> DiscoveryResult:
    started = time.monotonic()
    prefs = preferences_of(db, user)
    us = get_user_settings(db, user)
    before = dict(us.discovery_report or {})
    resolved: dict = dict(before.get("resolved") or {})
    S.load_facets(before.get("facets"))  # India filters found by earlier checks, also before a restart
    S.load_waits(before.get("waits"))  # sites still resting after a bot check or rate limit, also before a restart
    workers = max(1, get_settings().discovery_workers)

    results = fetch_all(plan_sources(prefs), search_terms(prefs), resolved, workers, progress)  # 1
    now_iso = utcnow().isoformat()
    remember_boards(results, resolved, now_iso)
    results.sort(key=_company_first)
    ix = postings.PostingIndex.load(db, user)
    candidates = _candidates(prefs, results, ix, db)  # 2
    read_descriptions(candidates, workers, progress)  # 3
    new = _store_new(db, user, prefs, candidates, ix)  # 4
    db.commit()
    last = before.get("closing") or {}
    closing_report = closing.track(db, user, results, progress,  # 5, before the AI spends anything on closed jobs
                                   previous=last.get("counts"), silent=last.get("silent"))
    db.commit()
    scored = 0
    if llm and prefs.ai_per_run:  # 6
        progress("Ranking the best matches with AI", 0, 1)
        scored = ai_rerank(db, user, llm, prefs, prefs.ai_per_run, progress)
    _expire_stale(db, user)  # 7
    record_checks(db, user, [r for r, _ in results], resolved)  # 8: for the source registry

    report = [asdict(r) for r, _ in results]
    fetched = sum(r.fetched for r, _ in results)
    seconds = round(time.monotonic() - started, 1)
    us.discovery_ran_at = utcnow()
    us.discovery_report = {
        "ran_at": now_iso,
        "seconds": seconds,
        "fetched": fetched,
        "added": len(new),
        "ai_scored": scored,
        "closing": closing_report,
        "sources": report,
        "resolved": resolved,
        "facets": S.facet_snapshot(),
        "waits": S.wait_snapshot(),
    }
    db.commit()
    errors = [r.error for r, _ in results if r.error and not r.skipped]
    return DiscoveryResult(
        fetched=fetched, added=len(new), ai_scored=scored, errors=errors,
        sources=report, seconds=seconds, new_ids=[p.id for p in new],
    )


# ------------------------------------------------------------------ progress and locks
# One check or AI review per user at a time; its progress is what the Discover page shows.
_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()
_status: dict[int, dict] = {}
_status_guard = threading.Lock()
_threads: dict[int, threading.Thread] = {}


def _lock_for(user_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(user_id, threading.Lock())


def _starting(started_at: str | None = None) -> dict:
    return {
        "state": "running", "phase": "Starting", "done": 0, "total": 0,
        "started_at": started_at or utcnow().isoformat(), "finished_at": None, "result": None, "error": None,
    }


def _set_status(user_id: int, **kw) -> None:
    with _status_guard:
        _status.setdefault(user_id, {}).update(kw)


def discovery_status(user_id: int) -> dict | None:
    with _status_guard:
        st = _status.get(user_id)
        return dict(st) if st else None


def wait_for_discovery(user_id: int, timeout: float | None = None) -> None:
    """Block until a background check for this user finishes (used by tests and the CLI)."""
    t = _threads.get(user_id)
    if t:
        t.join(timeout)


def run_discovery(db: Session, user: User, llm: LLM | None, progress: Progress | None = None) -> DiscoveryResult:
    """Run one check now. Every run (button, ?wait=true or the scheduler) reports its progress, so the
    Discover page shows a scheduled check while it runs."""
    uid = user.id
    lock = _lock_for(uid)
    if not lock.acquire(blocking=False):
        raise DiscoveryBusy("A check is already running.")
    with _status_guard:
        current = _status.get(uid) or {}
        _status[uid] = _starting(current.get("started_at") if current.get("state") == "running" else None)

    def report(phase: str, done: int, total: int) -> None:
        _set_status(uid, phase=phase, done=done, total=total)
        if progress:
            progress(phase, done, total)

    try:
        result = _run(db, user, llm, report)
        # recorded before the lock is released, so a check started right after can't be overwritten by this one
        _set_status(uid, state="done", phase="Done", result=result.as_dict(), finished_at=utcnow().isoformat())
        return result
    except Exception:
        _set_status(uid, state="error", error="The check failed unexpectedly (details are in the server log).",
                    finished_at=utcnow().isoformat())
        raise
    finally:
        lock.release()


def run_review(db: Session, user: User, llm: LLM, limit: int) -> int:
    """Have the AI review the next `limit` postings waiting for it (the "Review now" button). Shares the check's
    lock and progress, so the two never overlap and the Discover page shows either one the same way."""
    uid = user.id
    lock = _lock_for(uid)
    if not lock.acquire(blocking=False):
        raise DiscoveryBusy("A check is already running.")
    _set_status(uid, state="running", phase="Reviewing postings with AI", done=0, total=limit,
                started_at=utcnow().isoformat(), finished_at=None, result=None, error=None)
    try:
        n = ai_rerank(db, user, llm, preferences_of(db, user), limit,
                      lambda phase, done, total: _set_status(uid, phase=phase, done=done, total=total))
        db.commit()
        _set_status(uid, state="done", phase="Done", result={"kind": "review", "ai_scored": n},
                    finished_at=utcnow().isoformat())
        return n
    except Exception:
        _set_status(uid, state="error", error="The AI review failed unexpectedly (details are in the server log).",
                    finished_at=utcnow().isoformat())
        raise
    finally:
        lock.release()


# ------------------------------------------------------------------ in the background
def _start(factory: sessionmaker, user_id: int, name: str, job: Callable[[Session, User], object]) -> tuple[dict, threading.Thread | None]:
    current = discovery_status(user_id)
    if (current and current.get("state") == "running") or _lock_for(user_id).locked():
        return current or {"state": "running", "phase": "Already running", "done": 0, "total": 0}, None
    with _status_guard:
        _status[user_id] = _starting()

    def work() -> None:
        with factory() as db:
            try:
                user = db.get(User, user_id)
                if user is None:
                    raise DiscoveryError("Account not found.")
                job(db, user)  # sets the status as it goes, including "done"
            except DiscoveryBusy:  # the run that holds the lock reports its own progress and result
                _set_status(user_id, phase="Another check is already running")
            except Exception:
                log.exception("%s failed for user %s", name, user_id)
                db.rollback()
                _set_status(user_id, state="error", error=f"The {name} failed unexpectedly (details are in the server log).",
                            finished_at=utcnow().isoformat())

    t = threading.Thread(target=work, name=f"{name.replace(' ', '-')}-{user_id}", daemon=True)
    _threads[user_id] = t
    t.start()
    return discovery_status(user_id) or {}, t


def start_discovery(factory: sessionmaker, user_id: int, llm: LLM | None) -> tuple[dict, threading.Thread | None]:
    """Start a check in the background unless one is already running. Returns (status, thread)."""
    return _start(factory, user_id, "check", lambda db, user: run_discovery(db, user, llm))


def start_review(factory: sessionmaker, user_id: int, llm: LLM, limit: int) -> tuple[dict, threading.Thread | None]:
    """Start an AI review of waiting postings in the background, unless a check or review is running."""
    return _start(factory, user_id, "AI review", lambda db, user: run_review(db, user, llm, limit))
