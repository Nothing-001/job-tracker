"""Job discovery: one check gathers openings from every source you've chosen, keeps the ones that fit your
preferences, scores them against your resume, and records how each source did.

A check, step by step (_run):
  1. read every source in parallel                         fetching.fetch_all
  2. drop postings that don't fit, and ones already stored  filters.filter_reason, postings.PostingIndex
     (a stored job found again notes the source in also_on)
  3. fetch full descriptions for the ones that survive, and  fetching.read_descriptions
     for stored ones that still lack theirs
  4. keep the pay that jobs in India state, store the new    postings.keep_stated_pay, postings.store,
     ones, fill in the others, score them all                texts.fill, postings.score
     (a job put up again after it closed is linked to the earlier posting: repost_of)
  5. mark jobs that were taken down (or are back)           closing.track
  6. put the listings of each job under one card             same.put_together
  7. read some pages that only list a job, for the way to    originals.look_for_some
     the company's own posting, and see whether it's gone
  8. have the AI look at the new titles, review the most    matching.look_at_titles, matching.ai_rerank,
     promising jobs and estimate what the good ones pay      pay_estimates.estimate_waiting
  9. expire old unseen postings and save the report the Sources tab shows
  10. add each source's outcome to its counts for the source registry  registry.record_checks

It saves as it goes, after 4, 5, 6 and 7 and after each answer in 8. SQLite lets one connection write at a time,
so nothing may be left unsaved while a site or the AI is being asked: whatever you save meanwhile would have to wait
for the check, and fail after 30 seconds.

A check and an AI review ("Review now") never run at once: both take the account's turn (CHECKS), which also keeps the
progress Discover shows. The curated employer list is in catalog.py; the readers for each site in sources/.
"""

import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import get_settings
from ..llm import LLM
from ..models import JobPosting, User
from ..user_settings import Preferences, get_user_settings, preferences_of
from . import campus, closing, originals, pay_estimates, postings, same, texts
from . import sources as S
from .background import Turns
from .fetching import Fetched, SourceResult, fetch_all, plan_sources, read_descriptions, remember_boards, search_terms
from .filters import COMPANY_KINDS, EXPIRE_DAYS, LAST_CONFIRMED, company_source, filter_reason, left_out, location_ok
from .matching import Progress, ai_rerank, look_at_titles, promising
from .registry import record_checks
from .sources import RawPosting

Candidates = list[tuple[SourceResult, RawPosting]]
New = list[tuple[SourceResult, JobPosting]]  # what a check stored, and where it came from


@dataclass
class DiscoveryResult:
    fetched: int
    added: int  # new ones you can see: jobs you leave out, or have from elsewhere, aren't counted
    ai_scored: int
    errors: list[str]
    sources: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    new_ids: list[int] = field(default_factory=list)  # the jobs this check brought that you didn't have

    def as_dict(self) -> dict:
        return asdict(self)

    def in_short(self) -> dict:
        """For the website, which asks how the check is going every moment: the numbers, without each source's own."""
        return {"sources": len(self.sources), "failed": sum(not s["ok"] and not s["skipped"] for s in self.sources),
                "fetched": self.fetched, "added": self.added, "ai_scored": self.ai_scored}


# ------------------------------------------------------------------ one check
def _company_first(item: tuple[SourceResult, list[RawPosting]]) -> int:
    """Company boards before search APIs: when both list a job, keep the copy that links to the application."""
    return 0 if S.kind_of(item[0].token) in COMPANY_KINDS + ("auto",) else 1


def _candidates(prefs: Preferences, results: Fetched, ix: postings.PostingIndex, db: Session) -> tuple[Candidates, texts.Missing]:
    """Step 2: postings that fit your search and aren't stored yet (by link or by company, title and place); and, by id,
    the stored ones on your lists that lack a description this listing can lead to. A job seen again otherwise only notes
    the source and takes the pay its listing now states."""
    out: Candidates = []
    missing: texts.Missing = {}
    for res, raws in results:
        for raw in sorted(raws, key=lambda r: r.posted_at or datetime.min, reverse=True):  # of two openings with one name, the newer
            why = filter_reason(raw, prefs, company_source(raw.source))
            if why:
                res.drop(why)
                continue
            key = postings.key_of(raw)
            if ix.known(raw, key):
                pid = ix.seen_again(db, raw, key)
                if pid in ix.undescribed and (raw.details or raw.description):
                    missing.setdefault(pid, raw)
                continue
            ix.claim(raw, key)
            out.append((res, raw))
    return out, missing


def _store_new(db: Session, user: User, prefs: Preferences, candidates: Candidates, missing: texts.Missing,
               ix: postings.PostingIndex) -> New:
    """Step 4: store the candidates, now with full details. A description can reveal a job is elsewhere, or the
    same as one stored under a slightly different listing."""
    new: New = []
    stored: set[str] = set()
    for res, raw in candidates:
        if not raw.location and raw.india_checked:
            raw.location = "India"  # the site filtered to India but names no city ("3 Locations")
        if not location_ok(raw.location, prefs, raw.india_checked):
            res.drop("location")  # the details call showed it's somewhere else
            continue
        key = postings.key_of(raw)
        if ix.find(raw, key) is not None:  # its full location made it match a stored job
            ix.seen_again(db, raw, key)
            continue
        if key in stored:  # two listings that turned out to be the same job
            continue
        stored.add(key)
        new.append((res, postings.store(db, user, raw, key, ix)))
    postings.save_sightings(db, ix)
    postings.score(db, user, prefs, [p for _, p in new] + texts.fill(db, missing), all_again=True)
    return new


def _count_news(db: Session, user: User, prefs: Preferences, new: New) -> list[JobPosting]:
    """After step 7, which can show that two listings lead to one posting: the jobs this check brought that you didn't have. It
    counts for each source the ones on your list."""
    news = same.put_together(db, user, prefs, [p for _, p in new])
    ids = {p.id for p in news}
    for res, p in new:
        why = left_out(p, prefs) if p.id in ids else "same"
        if why:
            res.drop(why)  # stored, but not on your list
        else:
            res.kept += 1
    return news


def _expire_stale(db: Session, user: User) -> None:
    """Step 9: new postings no check has confirmed for EXPIRE_DAYS drop off the New list, with their other listings
    (filters.last_confirmed: a job its site still lists stays, however long ago it was first found)."""
    old = db.scalars(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.status == "new",
                                              utcnow() - timedelta(days=EXPIRE_DAYS) > LAST_CONFIRMED)).all()
    for p in (*old, *(x for copies in same.copies_of(db, old).values() for x in copies)):
        p.status = "expired"


def _ask_ai(db: Session, user: User, llm: LLM, prefs: Preferences, limit: int, progress: Progress) -> int:
    """Step 8, and what "Review now" does. Returns how many jobs the AI reviewed."""
    llm = llm.in_background()
    look_at_titles(db, user, llm, prefs, progress)
    reviewed = ai_rerank(db, user, llm, prefs, limit, progress)
    pay_estimates.estimate_waiting(db, user, llm, prefs, progress)
    return reviewed


def _run(db: Session, user: User, llm: LLM | None, progress: Progress) -> DiscoveryResult:
    started = time.monotonic()
    prefs = preferences_of(db, user)
    us = get_user_settings(db, user)
    before = dict(us.discovery_report or {})
    resolved: dict = dict(before.get("resolved") or {})
    S.load_facets(before.get("facets"))  # India filters found by earlier checks, also before a restart
    workers = max(1, get_settings().discovery_workers)

    terms = search_terms(prefs, before.get("sources"), campus.paid(user.id))
    results = fetch_all(plan_sources(prefs), terms, resolved, workers, progress)  # 1
    now_iso = utcnow().isoformat()
    remember_boards(results, resolved, now_iso)
    results.sort(key=_company_first)
    ix = postings.PostingIndex.load(db, user)
    candidates, missing = _candidates(prefs, results, ix, db)  # 2
    promise, by_title = promising(prefs), {id(raw): ix.undescribed[pid] for pid, raw in missing.items()}
    read_descriptions([raw for _, raw in candidates] + list(missing.values()),  # 3, best first
                      lambda raw: (by_title.get(id(raw), postings.UNSEEN), *promise(raw)), workers, progress)
    postings.keep_stated_pay(db, user, (raw for _, raws in results for raw in raws), prefs.roles)  # 4
    new = _store_new(db, user, prefs, candidates, missing, ix)
    db.commit()
    last = before.get("closing") or {}
    closing_report = closing.track(db, user, results, progress,  # 5, before the AI spends anything on closed jobs
                                   previous=last.get("counts"), silent=last.get("silent"))
    same.put_together(db, user, prefs)  # 6
    db.commit()
    listings_report = originals.look_for_some(db, user, prefs, progress)  # 7
    news = _count_news(db, user, prefs, new)
    db.commit()
    scored = 0
    if llm and prefs.ai_per_run:
        scored = _ask_ai(db, user, llm, prefs, prefs.ai_per_run, progress)  # 8
    _expire_stale(db, user)  # 9
    record_checks(db, user, [r for r, _ in results], resolved)  # 10: for the source registry

    report = [asdict(r) for r, _ in results]
    fetched, added = sum(r.fetched for r, _ in results), sum(r.kept for r, _ in results)
    seconds = round(time.monotonic() - started, 1)
    us.discovery_ran_at = utcnow()
    us.discovery_report = {
        "ran_at": now_iso,
        "seconds": seconds,
        "fetched": fetched,
        "added": added,
        "ai_scored": scored,
        "closing": closing_report,
        "listings": listings_report,
        "sources": report,
        "resolved": resolved,
        "facets": S.facet_snapshot(),
    }
    db.commit()
    errors = [r.error for r, _ in results if r.error and not r.skipped]
    return DiscoveryResult(
        fetched=fetched, added=added, ai_scored=scored, errors=errors,
        sources=report, seconds=seconds, new_ids=[p.id for p in news],
    )


# ------------------------------------------------------------------ a check or a review, one at a time
CHECKS = Turns()


def _reporter(user_id: int) -> Progress:
    return lambda phase, done, total: CHECKS.tell(user_id, phase=phase, done=done, total=total)


def run_discovery(db: Session, user: User, llm: LLM | None) -> DiscoveryResult:
    """Run one check now. Every run (button, ?wait=true or the scheduler) reports its progress, so the Discover page
    shows a scheduled check while it runs."""
    with CHECKS.turn(user.id, "check"):
        result = _run(db, user, llm, _reporter(user.id))
        CHECKS.tell(user.id, result=result.in_short())
        return result


def run_review(db: Session, user: User, llm: LLM, limit: int) -> int:
    """Have the AI review the next `limit` postings waiting for it (the "Review now" button)."""
    with CHECKS.turn(user.id, "AI review"):
        n = _ask_ai(db, user, llm, preferences_of(db, user), limit, _reporter(user.id))
        db.commit()
        CHECKS.tell(user.id, result={"kind": "review", "ai_scored": n})
        return n
