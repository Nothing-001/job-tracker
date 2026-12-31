"""How well a posting matches you: the quick keyword score, the AI's review, and the score Discover shows.

The learned and meaning-based rankers build on these in ranking.py.
"""

import hashlib
import logging
import math
import re
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from datetime import date, datetime
from itertools import zip_longest

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..llm import LLM, MAIN_PROVIDERS, LLMError
from ..models import Application, JobPosting, ResumeVersion, User
from ..textutil import tokens
from ..user_settings import Preferences, preferences_of
from .filters import canon_place, city_match, last_day, listed_on, outside_cities, posting_visible, wants_all_india
from .fit import graduates, in_words, is_internship, over_level, stated_years, takes, years_named
from .pay import surely_at_most
from .sources import RawPosting, describable

log = logging.getLogger("uvicorn.error")

Progress = Callable[[str, int, int], None]  # (phase, done, total)

CAP_NOT_FOR_YOU = 35  # the most a job can score that isn't one for you (not_for_you)
CAP_LOW_PAY = 10  # and one that's certain to pay less than you'd accept
SECOND_LOOK = 20  # points: a review this far under your minimum isn't made again, because it wouldn't reach it
MATCH_BATCH = 6  # postings per AI request: the resume and instructions are sent once for all of them
MATCH_BATCH_SMALL = 2  # when a free backup answers: free tiers cap tokens per request
TITLES_BATCH = 110  # titles per AI request
TITLES_BATCH_SMALL = 55
TITLES_PER_CHECK = 440  # after a change of settings brings in hundreds, the rest wait for the next check


def resume_text_for(db: Session, user: User) -> str:
    """Your resumes, without the versions tailored from them. The newest comes first: the AI is shown only so much
    (prompts.match_prompt), and what's cut off is then from an older one."""
    bases = db.scalars(select(ResumeVersion.content).where(ResumeVersion.user_id == user.id, ResumeVersion.parent_id.is_(None))
                       .order_by(ResumeVersion.id.desc()))
    return "\n\n".join(filter(None, bases))[:20000]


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


ENOUGH_WORDS = 100  # different words a posting needs for its score to count in full


def _words(p: JobPosting) -> set[str]:
    return set(tokens(f"{p.title} {p.description or ''}"))


def keyword_scores(resume_text: str, prefs: Preferences, postings: list[JobPosting], among: list[JobPosting] | None = None) -> None:
    """A quick 0-100 pre-ranking: how much of each posting's vocabulary your resume covers, plus fit signals. How rare a
    word is counts, and that's judged among all of your postings (`among`; these ones by default), so scores from
    different checks compare. A few words can't show much: under ENOUGH_WORDS the coverage counts in proportion, or a bare
    title ("Software Engineer") would beat every job that says what it wants."""
    docs = [_words(p) for p in postings]
    corpus = docs if among is None or among is postings else [_words(p) for p in among]
    df = Counter(t for d in corpus for t in d)
    n = len(corpus) + 1
    have = set(tokens(resume_text + " " + " ".join(prefs.roles)))
    role_sets = role_token_sets(prefs.roles)
    places = [canon_place(x) for x in prefs.locations]
    for p, d in zip(postings, docs, strict=True):
        if not d:
            p.keyword_score = 0.0
            continue
        w = {t: math.log((n + 1) / (df[t] + 0.5)) + 0.2 for t in d}
        coverage = sum(w[t] for t in d if t in have) / sum(w.values())
        score = min(85.0, coverage * 190) * min(1.0, len(d) / ENOUGH_WORDS)
        title_tokens = set(tokens(p.title))
        if any(rs and rs <= title_tokens for rs in role_sets):
            score += 15
        if city_match(p.location, places):
            score += 5
        if over_level(stated_years(p.description), prefs.level):
            score -= 25
        p.keyword_score = round(max(0.0, min(100.0, score)), 1)


def promising(prefs: Preferences) -> Callable[[RawPosting], tuple]:
    """For choosing whose description to read first, from what a listing says: one of your roles in the title, then one of
    your cities, then the newest."""
    role_sets, places = role_token_sets(prefs.roles), [canon_place(x) for x in prefs.locations]

    def rank(raw: RawPosting) -> tuple:
        title = set(tokens(raw.title))
        return any(rs and rs <= title for rs in role_sets), city_match(raw.location, places), raw.posted_at or datetime.min
    return rank


# ------------------------------------------------------------------ the score shown
def not_for_you(p: JobPosting, prefs: Preferences) -> str | None:
    """Why a job isn't one for you, whatever the AI or your keywords say: there may be no opening behind it (same.mark_templates),
    its last day to apply has passed, it asks for more experience than your level, or for people who graduate in other years
    than you do (Your details), or it's certain to pay less than you'd accept. None for the rest. Worked out when it's used, so a
    change to your settings counts at once."""
    if p.same_text:
        return f"Made from a template: {listed_on(p)} has the same text for {p.same_text} companies"
    if (day := last_day(p)) and day < date.today():
        return f"Applications closed on {in_words(day)}"
    if over_level(years := stated_years(p.description), prefs.level):
        return f"Asks for {years}+ years of experience"
    if (asked := years_named(p)) and takes(asked, prefs.graduates_in) is False:
        return f"For {graduates(*asked)}; you graduate in {prefs.graduates_in}"
    if pays := pays_too_little(p, prefs):
        return f"Pays at most {pays:.3g} lakhs a year; you want {prefs.least_pay:.3g} or more"
    return None


def pays_too_little(p: JobPosting, prefs: Preferences) -> float | None:
    """What a job pays at most, in lakhs a year, when it's certain and less than you'd accept. An estimate never counts, and an
    internship's stipend isn't a year's pay."""
    pays = surely_at_most(p.pay)
    return pays if pays and pays < prefs.least_pay and not is_internship(p.title, p.description) else None


# How a reason of not_for_you starts, and the words with which the AI says the same.
_SAYS_SO = {"Applications": r"deadline|\bclos(?:ed|ing)\b", "Asks": r"\byears?\b|\byrs?\b", "Pays": r"\bpay|salary|stipend|\bctc\b|lakh|\blpa\b",
            "Made": r"\btemplate\b"}


def _named_first(why: str, gaps: list) -> list:
    """The gaps, with why the job isn't for you before them, unless one of them already says so. For other graduation years it
    says so by naming one of them (the last year in `why` is yours)."""
    said = _SAYS_SO.get(why.split()[0]) or "|".join(re.findall(r"20\d\d", why)[:-1])
    return gaps if any(re.search(said, g, re.I) for g in gaps) else [why, *gaps][:3]


def capped[N: (int, float)](p: JobPosting, score: N, prefs: Preferences) -> N:
    """A score as it counts for you: a job that isn't one for you stays below the default "show matches from" score, and one that
    pays too little far below it."""
    most = CAP_LOW_PAY if pays_too_little(p, prefs) else CAP_NOT_FOR_YOU if not_for_you(p, prefs) else score
    return min(score, most)


def ai_verdict(p: JobPosting, prefs: Preferences) -> tuple[int | None, list]:
    """The AI's score and gaps as shown to you, with what keeps the job from being one for you named among the gaps."""
    gaps, why = list(p.ai_gaps or []), not_for_you(p, prefs)
    if p.ai_score is None:
        return None, gaps
    return capped(p, p.ai_score, prefs), _named_first(why, gaps) if why else gaps


OUTSIDE_CITIES_PENALTY = 10  # points off a job in India but outside your cities, when you track all of India


def place_penalty(p: JobPosting, prefs: Preferences) -> int:
    """Points taken off for a job outside your cities. Deterministic and applied when the score is shown, so a change
    to your locations takes effect on every stored job, AI-reviewed or not, without a new review."""
    return OUTSIDE_CITIES_PENALTY if outside_cities(p.location, prefs) else 0


def display_score(p: JobPosting, prefs: Preferences) -> float:
    """The score a job has everywhere it's shown, sorted by or counted as a strong match: the AI's (capped for a job
    that isn't for you), else your ranker's score (services/ranking.py; the keyword score by default) with the same cap,
    less a few points for a job outside your cities when you track all of India. It always needs your settings: the
    same job without them would show a different score."""
    score = next(s for s in (p.ai_score, p.rank_score, p.keyword_score) if s is not None)
    return max(0.0, capped(p, float(score), prefs) - place_penalty(p, prefs))


# ------------------------------------------------------------------ AI review
def pref_text(prefs: Preferences) -> str:
    where = f"Locations: {', '.join(prefs.locations)} (remote ok: {prefs.remote_ok})"
    cities = [x for x in prefs.locations if x.strip() and canon_place(x) not in ("india", "remote")]
    if wants_all_india(prefs) and cities:
        where += (f". A job anywhere in India is acceptable; {', '.join(cities)} are the preferred cities. Don't "
                  "lower a score for the city: the app adjusts for it.")
    return f"Roles: {', '.join(prefs.roles)}\n{where}\nLevel: {prefs.level}"


def about_you(resume: str, prefs: Preferences) -> str:
    """A short fingerprint of what the AI is told about you: another one once your resume, roles, places or level change."""
    return hashlib.sha256(f"{resume}\n{pref_text(prefs)}".encode()).hexdigest()[:12]


def job_for_ai(p: JobPosting) -> dict:
    """What the AI is told about one posting."""
    return {"id": str(p.id), "title": p.title, "company": p.company, "location": p.location, "description": p.description,
            "years": stated_years(p.description)}


def answered[T: M.TitleFit | M.PayGuess](batch: Sequence[JobPosting], answers: list[T]) -> Iterator[tuple[JobPosting, T]]:
    """Each job with the AI's answer about it, once. Asked about a single job, the first answer is about that one,
    whatever id it gives."""
    waiting = {str(p.id): p for p in batch}
    for a in answers:
        p = waiting.pop(a.id, None) or (waiting.popitem()[1] if waiting and len(batch) == 1 else None)
        if p is not None:
            yield p, a


def awaits_review(p: JobPosting, prefs: Preferences) -> bool:
    """The AI hasn't reviewed this job, and would. A job that isn't for you is left out: whatever the AI said, its score
    would be capped below the minimum, so a review would spend AI usage without changing what you see. So is a job whose
    description the app has yet to read from its site, because from a title the AI can only guess, and one that's probably gone."""
    unread = not p.description and describable(p.source)
    return p.ai_score is None and not unread and not p.gone and not not_for_you(p, prefs)


def _worth_more(p: JobPosting, claude: bool, basis: str) -> bool:
    """Whether a review made now, by Claude or by a free backup, is worth more than the one the job has: that one was made for
    another resume or search (`basis`: about_you), or Claude takes over from a backup. A backup never replaces Claude's."""
    if p.ai_score is None:
        return True
    old, claudes = p.ai_basis != basis, p.ai_by is None or p.ai_by in MAIN_PROVIDERS
    return old or not claudes if claude else old and not claudes


def _open_jobs(db: Session, user: User, statuses: list[str], which: ColumnElement[bool]) -> list[JobPosting]:
    """Jobs still up that you haven't decided on, newest first. Not one that its own site said is gone: it's about to be closed."""
    return list(db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(statuses), JobPosting.closed_at.is_(None), JobPosting.gone == 0, which)
        .order_by(JobPosting.id.desc())))


def _title_line(p: JobPosting) -> str:
    years = stated_years(p.description)
    return " | ".join((str(p.id), p.title[:90], p.company[:40], (p.location or "?")[:40], "?" if years is None else str(years)))


def look_at_titles(db: Session, user: User, llm: LLM, prefs: Preferences, progress: Progress) -> None:
    """Have the AI guess how well the jobs it hasn't seen would fit, from their title, company and place alone: a hundred in
    one request, where a review reads six. It decides which jobs are reviewed first (review_candidates) and whose
    description a check reads first. On reviewed jobs (24 Dec) Claude's guesses put them in an order much closer to the
    reviews' than the keyword score does (a rank correlation of 0.6 against 0.25), and the backups' came next (0.5)."""
    resume = resume_text_for(db, user)
    new = [p for p in _open_jobs(db, user, ["new"], JobPosting.ai_score.is_(None))
           if p.title_score is None and posting_visible(p, prefs) and not not_for_you(p, prefs)][:TITLES_PER_CHECK]
    if not resume.strip():
        return
    seen = 0
    for batch in llm.batches(new, TITLES_BATCH, TITLES_BATCH_SMALL):
        progress(f"Looking at {len(new)} new titles with AI", seen, len(new))
        seen += len(batch)
        prompt = P.titles_prompt(resume, pref_text(prefs), [_title_line(p) for p in batch])
        try:
            looked = llm.ask(P.BASE_SYSTEM, prompt, M.TitlesOut, "titles")
        except LLMError as e:
            log.warning("Looking at titles stopped: %s", e)
            return
        for p, fit in answered(batch, looked.jobs):
            p.title_score = fit.score
        db.commit()


def review_candidates(db: Session, user: User, prefs: Preferences, limit: int, claude: bool, basis: str) -> list[JobPosting]:
    """The next jobs for the AI to review, of those that still fit your settings: in turn the one whose title looked best
    to it (look_at_titles) and the one whose keywords match best, because each finds good jobs the other misses. Ones you
    saved are reviewed even when they aren't for you. Every second place goes to a job whose review is worth making again
    (_worth_more; claude: Claude can answer), best score first."""
    waiting = [p for p in _open_jobs(db, user, ["new", "saved"], JobPosting.ai_score.is_(None))
               if p.status == "saved" or (posting_visible(p, prefs) and awaits_review(p, prefs))]
    by_keywords = sorted(waiting, key=lambda p: p.keyword_score if p.rank_score is None else p.rank_score, reverse=True)
    by_title = sorted(by_keywords, key=lambda p: -1 if p.title_score is None else p.title_score, reverse=True)
    line = list(dict.fromkeys(p for pair in zip(by_title, by_keywords, strict=True) for p in pair))
    again = [p for p in _open_jobs(db, user, ["new", "saved"], JobPosting.ai_score >= prefs.min_score - SECOND_LOOK)  # worth_keeping
             if _worth_more(p, claude, basis) and (p.status == "saved" or (posting_visible(p, prefs) and not not_for_you(p, prefs)))]
    again.sort(key=lambda p: p.ai_score or 0, reverse=True)
    return [p for pair in zip_longest(line, again) for p in pair if p][:limit]


def _review(llm: LLM, resume: str, prefs: Preferences, batch: list[JobPosting]) -> int:
    """Have the AI review these postings in one request. Returns how many it scored."""
    prompt, basis = P.match_prompt(resume, pref_text(prefs), [job_for_ai(p) for p in batch]), about_you(resume, prefs)
    out = llm.ask(P.BASE_SYSTEM, prompt, M.MatchOut, "match")
    scored = 0
    for p, fit in answered(batch, out.jobs):
        if not _worth_more(p, out.by in MAIN_PROVIDERS, basis):
            continue  # Claude was to look again, and a backup answered
        p.ai_score, p.ai_summary, p.ai_reasons, p.ai_gaps = fit.score, fit.summary[:500], fit.reasons[:3], fit.gaps[:3]
        p.ai_by, p.ai_basis = out.by, basis
        scored += 1
    return scored


def resume_fit(llm: LLM, resume: str, prefs: Preferences, app: Application) -> int | None:
    """How well one version of your resume fits the job of an application, judged as the jobs in Discover are."""
    job = JobPosting(id=app.id, title=app.role, company=app.company, location=app.location, description=app.jd_text)
    _review(llm, resume, prefs, [job])
    return job.ai_score


def forget_review(p: JobPosting) -> None:
    """Its description has come in, so what the AI made of the title alone, pay included, no longer counts."""
    p.ai_score, p.ai_by, p.ai_basis, p.ai_summary, p.ai_reasons, p.ai_gaps = None, None, None, None, [], []
    if p.pay and p.pay["source"] == "ai":
        p.pay = None


def worth_keeping(score: int | None, prefs: Preferences) -> bool:
    """Whether a review of a poorer text still counts until the AI has read the better one. It looks again only from a score up
    (review_candidates), so a job below that starts anew, or it would never be read."""
    return score is not None and score >= prefs.min_score - SECOND_LOOK


def ai_rerank(db: Session, user: User, llm: LLM, prefs: Preferences, limit: int, progress: Progress | None = None) -> int:
    """Have the AI review up to `limit` waiting postings, in batches, each saved before the next is asked for. Returns
    how many it scored."""
    resume = resume_text_for(db, user)
    if not resume.strip() or limit <= 0:
        return 0
    candidates = review_candidates(db, user, prefs, limit, llm.without_backups() is not None, about_you(resume, prefs))
    scored = asked = 0
    try:
        for batch in llm.batches(candidates, MATCH_BATCH, MATCH_BATCH_SMALL):
            if progress:
                progress(f"Reviewing {len(candidates)} postings with AI", asked, len(candidates))
            scored += _review(llm, resume, prefs, batch)
            asked += len(batch)
            db.commit()
    except LLMError as e:
        log.warning("AI job scoring stopped: %s", e)
    return scored


def ai_rerank_one(db: Session, user: User, llm: LLM, jp: JobPosting) -> None:
    """Have the AI review one posting now (one you imported)."""
    resume = resume_text_for(db, user)
    if not resume.strip():
        return
    try:
        _review(llm, resume, preferences_of(db, user), [jp])
    except LLMError as e:
        log.warning("AI job scoring failed: %s", e)
