"""How well a posting matches you: the quick keyword score, the AI's review, and the score Discover shows.

The learned and meaning-based rankers build on these in ranking.py.
"""

import logging
import math
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..llm import LLM, LLMError, complete_checked
from ..models import JobPosting, ResumeVersion, User
from ..textutil import tokens
from ..user_settings import Preferences, preferences_of
from .filters import canon_place, city_match, outside_cities, posting_visible, wants_all_india
from .fit import over_level, stated_years
from .pay import from_ai
from .pay_reference import PayReference

log = logging.getLogger("uvicorn.error")

Progress = Callable[[str, int, int], None]  # (phase, done, total)

AI_CAP_OVER_LEVEL = 35  # the most a job asking for 3+ years can score for an intern, fresher or junior search
MATCH_BATCH = 6  # postings per AI request: the resume and instructions are sent once for all of them
MATCH_BATCH_SMALL = 2  # when a free backup answers: free tiers cap tokens per request


def resume_text_for(db: Session, user: User) -> str:
    bases = db.scalars(
        select(ResumeVersion).where(ResumeVersion.user_id == user.id, ResumeVersion.parent_id.is_(None))
    ).all()
    return "\n\n".join((r.content or "") for r in bases)[:20000]


# ------------------------------------------------------------------ keyword score
# Job titles say the same job in other words ("SDE 1", "Software Development Engineer"): a role you list also
# matches these, so a posting isn't passed over for not copying your wording.
ROLE_ALIASES: dict[str, tuple[str, ...]] = {
    "software engineer": ("software development engineer", "software developer", "sde", "swe", "associate software engineer"),
    "software developer": ("software engineer", "software development engineer", "sde", "swe"),
    "backend engineer": ("backend developer", "back end engineer", "server side engineer"),
    "frontend engineer": ("frontend developer", "front end engineer", "ui engineer"),
    "full stack engineer": ("full stack developer", "fullstack engineer", "fullstack developer"),
    "machine learning engineer": ("ml engineer", "mle", "applied ml engineer", "machine learning developer"),
    "ai engineer": ("artificial intelligence engineer", "genai engineer", "llm engineer", "applied ai engineer"),
    "data scientist": ("applied scientist", "data science engineer"),
    "data engineer": ("big data engineer", "etl developer"),
    "embedded software engineer": (
        "firmware engineer", "embedded engineer", "embedded developer", "embedded systems engineer",
        "embedded software developer"),
}


def role_token_sets(roles: list[str]) -> list[set[str]]:
    """The word sets that make a title match one of your roles: each role as written, plus its usual other names."""
    out: list[set[str]] = []
    for role in roles:
        out.append(set(tokens(role)))
        for alias in ROLE_ALIASES.get(" ".join(role.lower().split()), ()):
            out.append(set(tokens(alias)))
    return out


def keyword_scores(resume_text: str, prefs: Preferences, postings: list[JobPosting]) -> None:
    """A quick 0-100 pre-ranking: how much of each posting's vocabulary your resume covers, plus fit signals."""
    if not postings:
        return
    docs = [set(tokens(f"{p.title} {p.title} {p.description or ''}")) for p in postings]
    df = Counter(t for d in docs for t in d)
    n = len(docs) + 1
    have = set(tokens(resume_text + " " + " ".join(prefs.roles)))
    role_sets = role_token_sets(prefs.roles)
    places = [canon_place(x) for x in prefs.locations]
    for p, d in zip(postings, docs, strict=True):
        if not d:
            p.keyword_score = 0.0
            continue
        w = {t: math.log((n + 1) / (df[t] + 0.5)) + 0.2 for t in d}
        coverage = sum(w[t] for t in d if t in have) / sum(w.values())
        score = min(85.0, coverage * 190)
        title_tokens = set(tokens(p.title))
        if any(rs and rs <= title_tokens for rs in role_sets):
            score += 15
        if city_match(p.location, places):
            score += 5
        if over_level(stated_years(p.description), prefs.level):
            score -= 25
        p.keyword_score = round(max(0.0, min(100.0, score)), 1)


# ------------------------------------------------------------------ the score shown
def _with_years_gap(gaps: list, years: int | None) -> list:
    """Name the experience a job asks for among its gaps, unless a gap already mentions years."""
    if any(re.search(r"\byears?\b|\byrs?\b", g, re.I) for g in gaps):
        return gaps
    return [f"Asks for {years}+ years of experience", *gaps][:3]


def capped_ai(p: JobPosting, level: str) -> tuple[int | None, list]:
    """The AI score and gaps as shown for your level: a job asking for more experience than your level is capped
    (also for postings reviewed before the cap existed, or when you change your level)."""
    gaps = list(p.ai_gaps or [])
    if p.ai_score is None:
        return None, gaps
    years = stated_years(p.description)
    if not over_level(years, level) or p.ai_score <= AI_CAP_OVER_LEVEL:
        return p.ai_score, gaps
    return AI_CAP_OVER_LEVEL, _with_years_gap(gaps, years)


OUTSIDE_CITIES_PENALTY = 10  # points off a job in India but outside your cities, when you track all of India


def place_penalty(p: JobPosting, prefs: Preferences) -> int:
    """Points taken off for a job outside your cities. Deterministic and applied when the score is shown, so a change
    to your locations takes effect on every stored job, AI-reviewed or not, without a new review."""
    return OUTSIDE_CITIES_PENALTY if outside_cities(p.location, prefs) else 0


def display_score(p: JobPosting, prefs: Preferences) -> float:
    """The score a job has everywhere it's shown, sorted by or counted as a strong match: the AI's (capped for a job
    above your level), else your ranker's score (services/ranking.py; the keyword score by default) with the same cap,
    less a few points for a job outside your cities when you track all of India. It always needs your settings: the
    same job without them would show a different score."""
    ai, _ = capped_ai(p, prefs.level)
    if ai is not None:
        score = float(ai)
    else:
        score = p.rank_score if p.rank_score is not None else p.keyword_score
        if over_level(stated_years(p.description), prefs.level):
            score = min(score, float(AI_CAP_OVER_LEVEL))  # the cap an AI score would get
    return max(0.0, score - place_penalty(p, prefs))


# ------------------------------------------------------------------ AI review
def pref_text(prefs: Preferences) -> str:
    where = f"Locations: {', '.join(prefs.locations)} (remote ok: {prefs.remote_ok})"
    cities = [x for x in prefs.locations if x.strip() and canon_place(x) not in ("india", "remote")]
    if wants_all_india(prefs) and cities:
        where += (f". A job anywhere in India is acceptable; {', '.join(cities)} are the preferred cities. Don't "
                  "lower a score for the city: the app adjusts for it.")
    return f"Roles: {', '.join(prefs.roles)}\n{where}\nLevel: {prefs.level}"


def job_for_ai(p: JobPosting, reference: PayReference | None = None) -> dict:
    """What the AI is told about one posting. `reference` adds pay other postings state, for a job with none of its own."""
    job: dict[str, Any] = {"id": str(p.id), "title": p.title, "company": p.company, "location": p.location, "description": p.description,
           "years": stated_years(p.description)}
    if reference is not None and (not p.pay or p.pay.get("source") == "ai"):
        lines = reference.lines(p)
        if lines:
            job["reference"] = lines
    return job


def _take_ai_pay(jp: JobPosting, item: M.PayFields) -> None:
    """An AI estimate never replaces pay the posting states (or Adzuna's figure)."""
    if jp.pay:
        return
    pay = from_ai(item)
    if pay:
        jp.pay = pay.as_dict()


def _apply_ai(p: JobPosting, item: M.MatchItem, level: str) -> None:
    """Store the AI's verdict. A job that asks for more experience than your level is capped below the default
    'show matches from' score, whatever the model said, and the gap is named."""
    score, gaps = item.score, list(item.gaps[:3])
    years = stated_years(p.description)
    if over_level(years, level):
        score = min(score, AI_CAP_OVER_LEVEL)
        gaps = _with_years_gap(gaps, years)
    p.ai_score, p.ai_summary = score, item.summary[:500]
    p.ai_reasons, p.ai_gaps = item.reasons[:3], gaps
    _take_ai_pay(p, item)


def awaits_review(p: JobPosting, prefs: Preferences) -> bool:
    """The AI hasn't reviewed this job, and would. A job that asks for more experience than your level (3+ years for an
    intern, fresher or junior search) is left out: whatever the AI said, its score would be capped below the minimum
    (AI_CAP_OVER_LEVEL), so a review would spend AI usage without changing what you see."""
    return p.ai_score is None and not over_level(stated_years(p.description), prefs.level)


def review_candidates(db: Session, user: User, prefs: Preferences, limit: int) -> list[JobPosting]:
    """Postings waiting for an AI review that still fit your settings, most promising (by keyword score) first. Ones
    you saved are reviewed even when they ask for more experience than your level."""
    rows = db.scalars(
        select(JobPosting)
        .where(JobPosting.user_id == user.id, JobPosting.status.in_(["new", "saved"]), JobPosting.ai_score.is_(None),
               JobPosting.closed_at.is_(None))
        .order_by(func.coalesce(JobPosting.rank_score, JobPosting.keyword_score).desc(), JobPosting.id.desc())
        .limit(max(limit * 10, 200))
    ).all()
    return [
        p for p in rows
        if p.status == "saved" or (posting_visible(p, prefs) and awaits_review(p, prefs))
    ][:limit]


def ai_rerank(db: Session, user: User, llm: LLM, prefs: Preferences, limit: int, progress: Progress | None = None) -> int:
    """Have the AI review up to `limit` waiting postings, in batches, each saved before the next is asked for. Returns
    how many it scored."""
    resume = resume_text_for(db, user)
    if not resume.strip() or limit <= 0:
        return 0
    candidates = review_candidates(db, user, prefs, limit)
    reference = PayReference(db, user.id)
    scored, i = 0, 0
    while i < len(candidates):
        if progress:
            progress(f"Reviewing {len(candidates)} postings with AI", i, len(candidates))
        # Sized per batch: if Claude hits its limit partway through, the rest go in batches a free backup takes.
        size = MATCH_BATCH_SMALL if getattr(llm, "small_requests", False) else MATCH_BATCH
        batch, i = candidates[i : i + size], i + size
        try:
            raw = complete_checked(llm, P.BASE_SYSTEM,
                                   P.match_prompt(resume, pref_text(prefs), [job_for_ai(p, reference) for p in batch]),
                                   P.MATCH_SCHEMA, M.MatchOut.model_validate, task="match")
            result = M.MatchOut.model_validate(raw)
        except (LLMError, ValidationError) as e:
            log.warning("AI job scoring failed: %s", e)
            break
        by_id = {p.id: p for p in batch}
        for item in result.jobs:
            p = by_id.pop(int(item.id), None) if item.id.isdigit() else None  # pop: each job scored once
            if p is None:
                continue
            _apply_ai(p, item, prefs.level)
            scored += 1
        db.commit()
    return scored


def ai_rerank_one(db: Session, user: User, llm: LLM, jp: JobPosting) -> None:
    """Have the AI review one posting now (one you imported)."""
    resume = resume_text_for(db, user)
    if not resume.strip():
        return
    prefs = preferences_of(db, user)
    try:
        raw = complete_checked(llm, P.BASE_SYSTEM, P.match_prompt(resume, pref_text(prefs), [job_for_ai(jp, PayReference(db, user.id))]),
                               P.MATCH_SCHEMA, M.MatchOut.model_validate, task="match")
        items = M.MatchOut.model_validate(raw).jobs
    except (LLMError, ValidationError) as e:
        log.warning("AI job scoring failed: %s", e)
        return
    if items:
        _apply_ai(jp, items[0], prefs.level)


def estimate_pay(db: Session, user: User, llm: LLM, jp: JobPosting) -> bool:
    """Ask the AI for one posting's pay range (when it states none). Returns whether one was stored."""
    if jp.pay and jp.pay.get("source") != "ai":
        return False
    level = preferences_of(db, user).level
    job = job_for_ai(jp, PayReference(db, user.id))
    try:
        item = M.PayFields.model_validate(
            complete_checked(llm, P.BASE_SYSTEM, P.pay_prompt(job, level), P.PAY_SCHEMA, M.PayFields.model_validate,
                             task="pay")
        )
    except (LLMError, ValidationError) as e:
        log.warning("AI pay estimate failed: %s", e)
        raise
    pay = from_ai(item)
    if not pay:
        return False
    jp.pay = pay.as_dict()
    return True
