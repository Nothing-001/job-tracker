"""Job discovery: gather openings from every source you've chosen, keep the ones that fit your preferences,
score them against your resume, and record how each source did.

Sources are in sources.py and the curated employer list in catalog.py. A check runs the sources in
parallel, drops postings that don't fit (wrong city, senior titles, non-tech roles, too old), fetches full
descriptions only for the postings that survive, stores the new ones, and asks the AI to rank the best few.
"""

import logging
import math
import re
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from functools import lru_cache

import httpx
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .. import ai_models as M
from .. import prompts as P
from ..config import get_settings
from ..llm import LLM, LLMError, complete_checked
from ..models import JobPosting, ResumeVersion, User, utcnow
from ..textutil import html_to_text, norm_company, norm_text, tokens
from ..user_settings import Preferences, get_user_settings, preferences_of
from . import catalog
from . import sources as S
from .fit import non_tech, over_level, remote_open_to_india, stated_years, too_senior
from .pay import from_ai, parse_pay
from .sources import DiscoveryError, RawPosting, is_indian

__all__ = ["DiscoveryError", "RawPosting", "add_postings", "import_posting", "run_discovery", "safe_fetch"]

log = logging.getLogger("uvicorn.error")

Progress = Callable[[str, int, int], None]  # (phase, done, total)

TECH_TITLE = re.compile(
    r"engineer|developer|scien|analyst|\bml\b|machine learning|\bai\b|data|software|\bsde\b|\bswe\b|embedded|"
    r"firmware|research|intern|graduate|trainee|programmer|devops|\bsre\b|backend|frontend|full.?stack|quant|vlsi|"
    r"hardware|asic|fpga|silicon|verification|validation|robotics|technical staff|\bmts\b|developer|architect",
    re.I,
)
COMPANY_KINDS = ("greenhouse", "lever", "ashby", "smartrecruiters", "workable", "workday", "eightfold", "oracle", "jibe",
                 "amazon", "radancy")
SEARCH_KINDS = ("adzuna", "jooble", "himalayas", "hn", "rss")
NCR = ("delhi", "new delhi", "noida", "greater noida", "gurugram", "ghaziabad", "faridabad", "ncr")
_SYNONYMS = {
    "bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata",
    "trivandrum": "thiruvananthapuram", "mysore": "mysuru", "cochin": "kochi", "vizag": "visakhapatnam",
}
REDETECT_DAYS = 7
DETECT_VERSION = 2  # bump when detection gets stricter, so boards found by the older lookup are checked again
DETAILS_PER_SOURCE = 12
DETAILS_TOTAL = 200


@lru_cache(maxsize=4096)  # place names repeat across postings and list loads
def _canon(s: str) -> str:
    s = s.lower()
    for a, b in _SYNONYMS.items():
        s = re.sub(rf"\b{a}\b", b, s)
    return s


def location_ok(location: str | None, prefs: Preferences, india_checked: bool = False) -> bool:
    if not location or not location.strip():
        return True  # unknown: keep it (the source either filtered by country or gave no location)
    wanted = [_canon(x) for x in prefs.locations if x.strip()]
    if not wanted:
        return True
    loc = _canon(location)
    if re.fullmatch(r"\s*(?:india|in|ind)\s*", loc):
        return True  # country-level only: could be any city
    if "remote" in loc:
        if not prefs.remote_ok:
            return any(w in loc for w in wanted if w != "india") or (india_checked and "india" in wanted)
        return remote_open_to_india(location)
    for w in wanted:
        if w == "india" and (is_indian(location) or india_checked):
            return True
        if w in NCR and any(n in loc for n in NCR):
            return True
        if w != "india" and w in loc:
            return True
    return False


def company_source(source: str) -> bool:
    return source.split(":", 1)[0] in COMPANY_KINDS + ("hn", "rss", "himalayas")


# Why a posting was left out; the Sources tab counts these per source.
DROP_REASONS = {
    "level": "above your level",
    "department": "not an engineering role",
    "location": "somewhere else",
    "age": "too old",
    "excluded": "a title you skip",
    "title": "no title",
}


def filter_reason(
    p: RawPosting | JobPosting, prefs: Preferences, company: bool, check_location: bool = True, india_checked: bool = False
) -> str | None:
    """None when the posting fits your search, else the first reason it doesn't (a DROP_REASONS key)."""
    title = (p.title or "").lower().strip()
    if not title:
        return "title"
    if any(k.strip() and k.strip().lower() in title for k in prefs.exclude_keywords):
        return "excluded"
    if too_senior(title, prefs.level):
        return "level"
    if p.posted_at and p.posted_at < utcnow() - timedelta(days=prefs.max_age_days):
        return "age"
    if company and not TECH_TITLE.search(title) and not any(r.lower() in title for r in prefs.roles):
        return "department"  # company boards list every department
    if non_tech(title, prefs.roles):
        return "department"
    india = india_checked or bool(getattr(p, "india_checked", False))
    if check_location and not location_ok(p.location, prefs, india):
        return "location"
    return None


def passes_filters(p: RawPosting, prefs: Preferences, company: bool, check_location: bool = True) -> bool:
    return filter_reason(p, prefs, company, check_location) is None


def posting_visible(p: JobPosting, prefs: Preferences) -> bool:
    """Whether a stored posting still fits your current settings, so Discover's New list follows them when you
    change them (and stale postings drop off). Jobs you imported yourself always show."""
    kind = p.source.split(":", 1)[0]
    if kind == "manual":
        return True
    return filter_reason(p, prefs, company_source(p.source), check_location=kind not in ("alert", "email")) is None


def city_match(location: str | None, places: list[str]) -> bool:
    """The posting is in one of your cities (places: your locations, canonicalised); "India" alone doesn't count."""
    loc = _canon(location or "")
    return bool(loc) and any((pl in loc) or (pl in NCR and any(x in loc for x in NCR)) for pl in places if pl != "india")


def keyword_scores(resume_text: str, prefs: Preferences, postings: list[JobPosting]) -> None:
    """A quick 0-100 pre-ranking: how much of each posting's vocabulary your resume covers, plus fit signals."""
    if not postings:
        return
    docs = [set(tokens(f"{p.title} {p.title} {p.description or ''}")) for p in postings]
    df = Counter(t for d in docs for t in d)
    n = len(docs) + 1
    have = set(tokens(resume_text + " " + " ".join(prefs.roles)))
    role_sets = [set(tokens(r)) for r in prefs.roles]
    places = [_canon(x) for x in prefs.locations]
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


def dedupe_key(company: str, title: str, location: str | None, url: str | None) -> str:
    key = f"{norm_company(company)}|{norm_text(title)}|{norm_text(location)}"
    if key.startswith("|") and url:
        key = "url|" + url.split("?")[0]
    return key[:400]


def _url_key(url: str | None) -> str | None:
    if not url:
        return None
    return re.sub(r"^https?://(www\.)?", "", url.split("#")[0].split("?")[0]).rstrip("/").lower()[:500] or None


def resume_text_for(db: Session, user: User) -> str:
    bases = db.scalars(
        select(ResumeVersion).where(ResumeVersion.user_id == user.id, ResumeVersion.parent_id.is_(None))
    ).all()
    return "\n\n".join((r.content or "") for r in bases)[:20000]


def _store(db: Session, user: User, raw: RawPosting, key: str) -> JobPosting:
    jp = JobPosting(
        user_id=user.id,
        source=raw.source[:60],
        external_id=(raw.external_id or None) and str(raw.external_id)[:120],
        dedupe_key=key,
        url=raw.url[:1000] if raw.url and raw.url.startswith(("http://", "https://")) else None,
        title=raw.title.strip()[:300],
        company=(raw.company or "").strip()[:200],
        location=(raw.location or None) and raw.location.strip()[:200],
        description=(raw.description or None) and raw.description[:20000],
        posted_at=raw.posted_at,
        status="new",
    )
    pay = raw.pay or parse_pay(raw.description)
    jp.pay = pay.as_dict() if pay else None
    db.add(jp)
    return jp


def _payless(db: Session, user: User) -> dict[str, int]:
    """Stored postings with no pay, or only an AI guess, by dedupe key and by link (→ id), so a later check can
    fill in pay a job platform lists for them (Ashby, Lever, Adzuna... fields). Descriptions aren't re-read:
    they were read when the posting was stored."""
    rows = db.execute(
        select(JobPosting.id, JobPosting.dedupe_key, JobPosting.url, JobPosting.pay).where(JobPosting.user_id == user.id)
    )
    out: dict[str, int] = {}
    for pid, key, url, pay in rows:
        if not pay or pay.get("source") == "ai":
            out[key] = pid
            if uk := _url_key(url):
                out[uk] = pid
    return out


def _refill_pay(db: Session, payless: dict[str, int], raw: RawPosting, *keys: str | None) -> None:
    if not raw.pay:
        return
    pid = next((payless[k] for k in keys if k and k in payless), None)
    jp = db.get(JobPosting, pid) if pid else None
    if jp and (not jp.pay or (jp.pay.get("source") == "ai" and raw.pay.source == "posting")):
        jp.pay = raw.pay.as_dict()


def _take_ai_pay(jp: JobPosting, item: M.PayFields) -> None:
    """An AI estimate never replaces pay the posting states (or Adzuna's figure)."""
    if jp.pay:
        return
    pay = from_ai(item)
    if pay:
        jp.pay = pay.as_dict()


def estimate_pay(db: Session, user: User, llm: LLM, jp: JobPosting) -> bool:
    """Ask the AI for one posting's pay range (when it states none). Returns whether one was stored."""
    if jp.pay and jp.pay.get("source") != "ai":
        return False
    level = preferences_of(db, user).level
    job = {"title": jp.title, "company": jp.company, "location": jp.location, "description": jp.description}
    try:
        item = M.PayFields.model_validate(
            complete_checked(llm, P.BASE_SYSTEM, P.pay_prompt(job, level), P.PAY_SCHEMA, M.PayFields.model_validate,
                             task="pay", tier="light")
        )
    except (LLMError, ValidationError) as e:
        log.warning("AI pay estimate failed: %s", e)
        raise
    pay = from_ai(item)
    if not pay:
        return False
    jp.pay = pay.as_dict()
    return True


def add_postings(db: Session, user: User, raws: list[RawPosting], prefs: Preferences | None = None) -> list[JobPosting]:
    """Store new postings from job-alert emails (skipping duplicates and ones that fail your filters)."""
    prefs = prefs or preferences_of(db, user)
    existing = set(db.scalars(select(JobPosting.dedupe_key).where(JobPosting.user_id == user.id)))
    payless = _payless(db, user)
    new: list[JobPosting] = []
    for raw in raws:
        company = company_source(raw.source)
        # Alerts are already the searches you set up, so only seniority/keyword/age filters apply to them.
        if not passes_filters(raw, prefs, company, check_location=company):
            continue
        key = dedupe_key(raw.company, raw.title, raw.location, raw.url)
        if key in existing:
            _refill_pay(db, payless, raw, key)
            continue
        existing.add(key)
        new.append(_store(db, user, raw, key))
    keyword_scores(resume_text_for(db, user), prefs, new)
    _rank_new(db, user, prefs, new)
    db.flush()
    return new


AI_CAP_OVER_LEVEL = 35  # the most a job asking for 3+ years can score for an intern, fresher or junior search


def _pref_text(prefs: Preferences) -> str:
    return (
        f"Roles: {', '.join(prefs.roles)}\nLocations: {', '.join(prefs.locations)} (remote ok: {prefs.remote_ok})\n"
        f"Level: {prefs.level}"
    )


def _job_for_ai(p: JobPosting) -> dict:
    return {"id": str(p.id), "title": p.title, "company": p.company, "location": p.location, "description": p.description,
            "years": stated_years(p.description)}


def capped_ai(p: JobPosting, level: str | None) -> tuple[int | None, list]:
    """The AI score and gaps as shown for your level: a job asking for more experience than your level is capped
    (also for postings reviewed before the cap existed, or when you change your level)."""
    if p.ai_score is None or level is None:
        return p.ai_score, list(p.ai_gaps or [])
    years = stated_years(p.description)
    if not over_level(years, level) or p.ai_score <= AI_CAP_OVER_LEVEL:
        return p.ai_score, list(p.ai_gaps or [])
    gaps = list(p.ai_gaps or [])
    if not any(re.search(r"\byears?\b|\byrs?\b", g, re.I) for g in gaps):
        gaps = [f"Asks for {years}+ years of experience", *gaps][:3]
    return AI_CAP_OVER_LEVEL, gaps


def display_score(p: JobPosting, level: str | None = None) -> float:
    """The score the Discover page shows, sorts by and counts as a strong match: the AI's (capped for a job above
    your level), else your ranker's score (services/ranking.py; the keyword score by default) with the same cap."""
    ai, _ = capped_ai(p, level)
    if ai is not None:
        return float(ai)
    base = p.rank_score if p.rank_score is not None else p.keyword_score
    if level and over_level(stated_years(p.description), level):
        return min(base, float(AI_CAP_OVER_LEVEL))  # the cap an AI score would get
    return base


def _rank_new(db: Session, user: User, prefs: Preferences, postings: list[JobPosting]) -> None:
    from .ranking import score_new  # ranking builds on this module

    score_new(db, user, prefs, postings)


def _apply_ai(p: JobPosting, item: M.MatchItem, level: str) -> None:
    """Store the AI's verdict. A job that asks for more experience than your level is capped below the default
    'show matches from' score, whatever the model said, and the gap is named."""
    score, gaps = item.score, list(item.gaps[:3])
    years = stated_years(p.description)
    if over_level(years, level):
        score = min(score, AI_CAP_OVER_LEVEL)
        if not any(re.search(r"\byears?\b|\byrs?\b", g, re.I) for g in gaps):
            gaps = [f"Asks for {years}+ years of experience", *gaps][:3]
    p.ai_score, p.ai_summary = score, item.summary[:500]
    p.ai_reasons, p.ai_gaps = item.reasons[:3], gaps
    _take_ai_pay(p, item)


def review_candidates(db: Session, user: User, prefs: Preferences, limit: int) -> list[JobPosting]:
    """Postings waiting for an AI review that still fit your settings, most promising (by keyword score) first.

    A job that asks for more experience than your level (3+ years for an intern, fresher or junior search) is left
    out: whatever the AI said, its score would be capped below the minimum (AI_CAP_OVER_LEVEL), so a review would
    spend AI usage without changing what you see. Ones you saved are still reviewed."""
    rows = db.scalars(
        select(JobPosting)
        .where(JobPosting.user_id == user.id, JobPosting.status.in_(["new", "saved"]), JobPosting.ai_score.is_(None),
               JobPosting.closed_at.is_(None))
        .order_by(func.coalesce(JobPosting.rank_score, JobPosting.keyword_score).desc(), JobPosting.id.desc())
        .limit(max(limit * 10, 200))
    ).all()
    return [
        p for p in rows
        if p.status == "saved" or (posting_visible(p, prefs) and not over_level(stated_years(p.description), prefs.level))
    ][:limit]


MATCH_BATCH = 6  # postings per AI request: the resume and instructions are sent once for all of them
MATCH_BATCH_SMALL = 2  # when a free backup answers: free tiers cap tokens per request


def ai_rerank(db: Session, user: User, llm: LLM, prefs: Preferences, limit: int, progress: Progress | None = None) -> int:
    resume = resume_text_for(db, user)
    if not resume.strip() or limit <= 0:
        return 0
    candidates = review_candidates(db, user, prefs, limit)
    scored, i = 0, 0
    while i < len(candidates):
        if progress:
            progress(f"Reviewing {len(candidates)} postings with AI", i, len(candidates))
        # Sized per batch: if Claude hits its limit partway through, the rest go in batches a free backup takes.
        size = MATCH_BATCH_SMALL if getattr(llm, "small_requests", False) else MATCH_BATCH
        batch, i = candidates[i : i + size], i + size
        try:
            raw = complete_checked(llm, P.BASE_SYSTEM,
                                   P.match_prompt(resume, _pref_text(prefs), [_job_for_ai(p) for p in batch]),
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
    return scored


# ------------------------------------------------------------------ planning a check
@dataclass
class PlannedSource:
    token: str  # what to fetch: 'lever:cred', 'workday:adobe.wd5/…', 'auto:razorpay', 'adzuna', 'rss:<url>'
    label: str
    company_id: str | None = None
    company: str | None = None  # display name passed to the fetcher


@dataclass
class SourceResult:
    token: str
    label: str
    company_id: str | None
    ok: bool = False
    fetched: int = 0
    kept: int = 0
    error: str | None = None
    seconds: float = 0.0
    resolved: str | None = None  # for auto: tokens, the board that was found ('' = none found)
    # Why a source was left out on purpose rather than failing: "robots" (the site asks automated tools not to
    # read it) or "no_feed" (a listed company with no public job feed; its careers page is linked instead).
    skipped: str | None = None
    note: str | None = None  # read only in part (e.g. rate-limited after the first pages): what happened
    dropped: dict[str, int] = field(default_factory=dict)  # openings left out, by DROP_REASONS key


def search_terms(prefs: Preferences) -> S.SearchTerms:
    places = [x for x in prefs.locations if x.strip() and x.strip().lower() not in ("india", "remote")]
    non_remote = [x for x in prefs.locations if x.strip().lower() != "remote"]
    india = all(x.strip().lower() == "india" or is_indian(x) for x in non_remote) if non_remote else True
    queries = list(dict.fromkeys(r.strip() for r in prefs.roles if r.strip()))[:4] or ["software engineer"]
    if prefs.level == "intern" and not any("intern" in q.lower() for q in queries):
        queries = (queries[:3] + ["intern"])[:4]
    return S.SearchTerms(queries=queries, places=places, india=india, remote_ok=prefs.remote_ok)


def plan_sources(prefs: Preferences) -> list[PlannedSource]:
    s = get_settings()
    plan: list[PlannedSource] = []
    for cid in prefs.companies:
        comp = catalog.BY_ID.get(cid)
        if comp is None:
            continue
        for tok in comp.sources:
            plan.append(PlannedSource(tok, comp.name, comp.id, comp.name))
    for tok in prefs.career_sites:
        comp = catalog.BY_TOKEN.get(tok)
        label = comp.name if comp else (tok.split(":", 1)[1] if ":" in tok else tok)
        plan.append(PlannedSource(tok, label, comp.id if comp else None, comp.name if comp else None))
    if prefs.use_adzuna and s.adzuna_app_id and s.adzuna_app_key:
        plan.append(PlannedSource("adzuna", "Adzuna"))
    if prefs.use_jooble and s.jooble_api_key:
        plan.append(PlannedSource("jooble", "Jooble"))
    if prefs.use_himalayas and prefs.remote_ok:
        plan.append(PlannedSource("himalayas", "Himalayas (remote)"))
    if prefs.use_hn:
        plan.append(PlannedSource("hn", "Hacker News: Who is hiring?"))
    for url in prefs.rss_feeds:
        plan.append(PlannedSource(f"rss:{url}", "Feed: " + re.sub(r"^https?://(www\.)?", "", url).split("/")[0]))
    seen: set[str] = set()
    out = []
    for p in plan:
        if p.token not in seen:
            seen.add(p.token)
            out.append(p)
    return out


def has_sources(prefs: Preferences) -> bool:
    return bool(plan_sources(prefs))


def _recent(iso: str | None, days: int) -> bool:
    try:
        return bool(iso) and utcnow() - datetime.fromisoformat(iso or "") < timedelta(days=days)
    except ValueError:
        return False


class _NoBoard(Exception):
    """An auto: source whose company has no board on any platform the app can read."""


def _fetch_auto(src: PlannedSource, key: str, terms: S.SearchTerms, resolved: dict, res: SourceResult) -> list[RawPosting]:
    """auto:<name>: use the board found last time; look again when it has gone, or has listed nothing for a week.
    When no board was found, look again weekly."""
    cached = resolved.get(src.token) or {}
    if cached.get("v") != DETECT_VERSION:  # found by an older, looser lookup
        cached = {}
    token = cached.get("to") or ""
    if token:
        try:
            raws = S.fetch_token(token, src.company, terms)
            if raws or _recent(cached.get("at"), REDETECT_DAYS):
                return raws
        except S.BoardNotFound:  # the company moved: find where to
            pass
    elif _recent(cached.get("at"), REDETECT_DAYS):
        raise _NoBoard
    found = res.resolved = S.detect(key) or ""
    if not found:
        raise _NoBoard
    return S.fetch_token(found, src.company, terms)


def _fetch_one(src: PlannedSource, terms: S.SearchTerms, resolved: dict) -> tuple[SourceResult, list[RawPosting]]:
    t0 = time.monotonic()
    res = SourceResult(src.token, src.label, src.company_id)
    raws: list[RawPosting] = []
    try:
        kind, _, key = src.token.partition(":")
        if kind == "auto":
            raws = _fetch_auto(src, key, terms, resolved, res)
        elif kind == "adzuna":
            raws = S.fetch_adzuna(terms)
        elif kind == "jooble":
            raws = S.fetch_jooble(terms)
        elif kind == "himalayas":
            raws = S.fetch_himalayas(terms)
        elif kind == "hn":
            raws = S.fetch_hn(terms)
        elif kind == "rss":
            raws = S.fetch_rss(key)
        else:
            raws = S.fetch_token(src.token, src.company, terms)
        res.ok, res.fetched = True, len(raws)
    except S.PartialResults as e:
        raws = e.raws
        res.ok, res.fetched, res.note = True, len(raws), str(e)
    except _NoBoard:
        if src.company_id:  # a listed company: not a failure, it just has no feed the app can read
            res.skipped = "no_feed"
            res.error = f"{src.label}: no public job feed found, so check its careers page yourself."
        else:
            res.error = (
                f"{src.label}: couldn't find its job board automatically. Paste a link to one of its job postings in "
                "Settings → Job search."
            )
    except S.RobotsDisallowed as e:
        res.skipped, res.error = "robots", str(e)
    except DiscoveryError as e:
        res.error = str(e)
    except httpx.TimeoutException:
        res.error = f"{src.label}: timed out."
    except httpx.HTTPError:
        res.error = f"{src.label}: couldn't connect."
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("Discovery source %s returned unexpected data: %r", src.token, e)
        res.error = f"{src.label}: returned data in an unexpected format."
    res.seconds = round(time.monotonic() - t0, 1)
    return res, raws


def _apply_details(raw: RawPosting) -> None:
    try:
        info = raw.details() if raw.details else {}
    except (DiscoveryError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.info("Couldn't fetch details for %s: %r", raw.url, e)
        return
    if info.get("title"):  # sites whose listing has only a link's words (Radancy) give the exact title here
        raw.title = info["title"]
    if info.get("description"):
        raw.description = info["description"]
    if info.get("location"):
        raw.location = info["location"]
    if info.get("posted_at") and not raw.posted_at:
        raw.posted_at = info["posted_at"]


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


_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock_for(user_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(user_id, threading.Lock())



def run_discovery(db: Session, user: User, llm: LLM | None, progress: Progress | None = None) -> DiscoveryResult:
    """Run one check now. Every run (button, ?wait=true or the scheduler) reports its progress, so the
    Discover page shows a scheduled check while it runs."""
    uid = user.id
    lock = _lock_for(uid)
    if not lock.acquire(blocking=False):
        raise DiscoveryBusy("A check is already running.")
    with _status_guard:
        started = (_status.get(uid) or {}).get("started_at") if (_status.get(uid) or {}).get("state") == "running" else None
        _status[uid] = {
            "state": "running", "phase": "Starting", "done": 0, "total": 0,
            "started_at": started or utcnow().isoformat(), "finished_at": None, "result": None, "error": None,
        }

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


def _run(db: Session, user: User, llm: LLM | None, progress: Progress) -> DiscoveryResult:
    started = time.monotonic()
    prefs = preferences_of(db, user)
    us = get_user_settings(db, user)
    report_before = dict(us.discovery_report or {})
    resolved: dict = dict(report_before.get("resolved") or {})
    S.load_facets(report_before.get("facets"))  # India filters found by earlier checks, also before a restart
    terms = search_terms(prefs)
    plan = plan_sources(prefs)

    # 1. fetch every source in parallel
    results: list[tuple[SourceResult, list[RawPosting]]] = []
    progress(f"Checking {len(plan)} sources", 0, len(plan))
    workers = max(1, get_settings().discovery_workers)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_fetch_one, src, terms, resolved) for src in plan]
        for i, f in enumerate(futures, 1):
            results.append(f.result())
            progress(f"Checked {i} of {len(plan)} sources", i, len(plan))
    now_iso = utcnow().isoformat()
    for res, _ in results:
        if res.resolved is not None:
            resolved[res.token] = {"to": res.resolved or None, "at": now_iso, "v": DETECT_VERSION}

    # 2. filter and de-duplicate (company boards first: their links go straight to the application)
    results.sort(key=lambda x: 0 if x[0].token.split(":", 1)[0] in COMPANY_KINDS + ("auto",) else 1)
    existing_keys = set(db.scalars(select(JobPosting.dedupe_key).where(JobPosting.user_id == user.id)))
    existing_urls = {_url_key(u) for u in db.scalars(select(JobPosting.url).where(JobPosting.user_id == user.id))}
    payless = _payless(db, user)
    candidates: list[tuple[SourceResult, RawPosting]] = []
    for res, raws in results:
        for raw in raws:
            why = filter_reason(raw, prefs, company_source(raw.source))
            if why:
                res.dropped[why] = res.dropped.get(why, 0) + 1
                continue
            uk = _url_key(raw.url)
            key = dedupe_key(raw.company, raw.title, raw.location, raw.url)
            if (uk and uk in existing_urls) or key in existing_keys:
                _refill_pay(db, payless, raw, key, uk)
                continue
            if uk:
                existing_urls.add(uk)
            existing_keys.add(key)
            candidates.append((res, raw))

    # 3. full descriptions (and exact locations) for the postings that survived, a capped number per source
    per_source: Counter = Counter()
    todo: list = []
    for res, raw in candidates:
        if raw.details and not raw.description and per_source[res.token] < DETAILS_PER_SOURCE and len(todo) < DETAILS_TOTAL:
            per_source[res.token] += 1
            todo.append(raw)
    if todo:
        progress(f"Reading {len(todo)} job descriptions", 0, len(todo))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for i, _ in enumerate(pool.map(_apply_details, todo), 1):
                if i % 10 == 0 or i == len(todo):
                    progress(f"Read {i} of {len(todo)} job descriptions", i, len(todo))

    # 4. store
    stored_keys = set(db.scalars(select(JobPosting.dedupe_key).where(JobPosting.user_id == user.id)))
    new: list[JobPosting] = []
    for res, raw in candidates:
        if not raw.location and raw.india_checked:
            raw.location = "India"  # the site filtered to India but names no city ("3 Locations")
        if not location_ok(raw.location, prefs, raw.india_checked):
            res.dropped["location"] = res.dropped.get("location", 0) + 1
            continue  # the details call showed it's somewhere else
        key = dedupe_key(raw.company, raw.title, raw.location, raw.url)
        if key in stored_keys:
            _refill_pay(db, payless, raw, key)
            continue
        stored_keys.add(key)
        new.append(_store(db, user, raw, key))
        res.kept += 1
    keyword_scores(resume_text_for(db, user), prefs, new)
    _rank_new(db, user, prefs, new)
    db.flush()

    # 5. which stored jobs were taken down, or are back (closing.py), before the AI spends anything on them
    from . import closing  # here, not at the top: closing uses this module's keys
    closing_report = closing.track(db, user, results, progress,
                                   previous=(report_before.get("closing") or {}).get("counts"))

    # 6. AI ranking of the most promising
    scored = 0
    if llm and prefs.ai_per_run:
        progress("Ranking the best matches with AI", 0, 1)
        scored = ai_rerank(db, user, llm, prefs, prefs.ai_per_run, progress)

    # 7. housekeeping and the report the Sources tab shows
    for old in db.scalars(
        select(JobPosting).where(
            JobPosting.user_id == user.id, JobPosting.status == "new", JobPosting.fetched_at < utcnow() - timedelta(days=30)
        )
    ):
        old.status = "expired"
    report = [asdict(r) for r, _ in results]
    seconds = round(time.monotonic() - started, 1)
    us.discovery_ran_at = utcnow()
    us.discovery_report = {
        "ran_at": now_iso,
        "seconds": seconds,
        "fetched": sum(r.fetched for r, _ in results),
        "added": len(new),
        "ai_scored": scored,
        "closing": closing_report,
        "sources": report,
        "resolved": resolved,
        "facets": S.facet_snapshot(),
    }
    db.commit()
    errors = [r.error for r, _ in results if r.error and not r.skipped]
    return DiscoveryResult(
        fetched=sum(r.fetched for r, _ in results), added=len(new), ai_scored=scored, errors=errors,
        sources=report, seconds=seconds, new_ids=[p.id for p in new],
    )


# ------------------------------------------------------------------ background checks (the "Check now" button)
_status: dict[int, dict] = {}
_status_guard = threading.Lock()
_threads: dict[int, threading.Thread] = {}


def wait_for_discovery(user_id: int, timeout: float | None = None) -> None:
    """Block until a background check for this user finishes (used by tests and the CLI)."""
    t = _threads.get(user_id)
    if t:
        t.join(timeout)


def discovery_status(user_id: int) -> dict | None:
    with _status_guard:
        st = _status.get(user_id)
        return dict(st) if st else None


def _set_status(user_id: int, **kw) -> None:
    with _status_guard:
        _status.setdefault(user_id, {}).update(kw)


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


def _start(factory: sessionmaker, user_id: int, name: str, job: Callable[[Session, User], object]) -> tuple[dict, threading.Thread | None]:
    current = discovery_status(user_id)
    if (current and current.get("state") == "running") or _lock_for(user_id).locked():
        return current or {"state": "running", "phase": "Already running", "done": 0, "total": 0}, None
    with _status_guard:
        _status[user_id] = {
            "state": "running", "phase": "Starting", "done": 0, "total": 0,
            "started_at": utcnow().isoformat(), "finished_at": None, "result": None, "error": None,
        }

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


# ------------------------------------------------------------------ labels for the UI
ALERT_PLATFORMS = [
    # (id, name, sender domains, where to switch alerts on)
    ("linkedin", "LinkedIn", ("linkedin.com",), "https://www.linkedin.com/jobs/"),
    ("naukri", "Naukri", ("naukri.com",), "https://www.naukri.com/"),
    ("indeed", "Indeed", ("indeed.com",), "https://in.indeed.com/"),
    ("glassdoor", "Glassdoor", ("glassdoor.com", "glassdoor.co.in"), "https://www.glassdoor.co.in/Job/index.htm"),
    ("internshala", "Internshala", ("internshala.com",), "https://internshala.com/"),
    ("unstop", "Unstop", ("unstop.com", "dare2compete.com"), "https://unstop.com/jobs"),
    ("instahyre", "Instahyre", ("instahyre.com",), "https://www.instahyre.com/"),
    ("cutshort", "Cutshort", ("cutshort.io",), "https://cutshort.io/jobs"),
    ("wellfound", "Wellfound", ("wellfound.com", "angel.co"), "https://wellfound.com/jobs"),
    ("foundit", "foundit (Monster)", ("foundit.in", "monsterindia.com"), "https://www.foundit.in/"),
    ("hirist", "hirist", ("hirist.tech", "hirist.com"), "https://www.hirist.tech/"),
    ("iimjobs", "iimjobs", ("iimjobs.com",), "https://www.iimjobs.com/"),
    ("peerlist", "Peerlist", ("peerlist.io",), "https://peerlist.io/jobs"),
    ("apna", "apna", ("apna.co",), "https://apna.co/"),
    ("shine", "Shine", ("shine.com",), "https://www.shine.com/"),
    ("timesjobs", "TimesJobs", ("timesjobs.com",), "https://www.timesjobs.com/"),
    ("amazon", "Amazon Jobs", ("amazon.jobs",), "https://www.amazon.jobs/"),
    ("workday", "Company careers sites (Workday)", ("myworkday.com", "myworkdayjobs.com"), None),
    ("smartrecruiters", "Company careers sites (SmartRecruiters)", ("smartrecruiters.com",), None),
    ("eightfold", "Company careers sites (Eightfold, e.g. Microsoft)", ("eightfold.ai",), None),
]
ALERT_NAMES = {pid: name for pid, name, _, _ in ALERT_PLATFORMS}
ALERT_DOMAINS = tuple(d for _, _, domains, _ in ALERT_PLATFORMS for d in domains)


def alert_platform(sender_domain: str) -> str:
    d = sender_domain.lower()
    for pid, _, domains, _ in ALERT_PLATFORMS:
        if any(d == x or d.endswith("." + x) for x in domains):
            return pid
    if d.endswith("google.com"):
        return "google"
    if d.endswith("microsoft.com"):
        return "microsoft"
    return "email"


def source_label(source: str) -> tuple[str, str | None]:
    """How the UI names where a posting came from, plus a credit link where a source asks for one."""
    kind, _, key = source.partition(":")
    if kind == "eightfold":
        comp = catalog.BY_TOKEN.get(source)
        return (f"{comp.name} careers" if comp else "Careers site"), None
    if kind == "amazon":
        return "Amazon careers", None
    if kind in COMPANY_KINDS:
        return S.platform_name(source), None
    if kind == "alert":
        name = ALERT_NAMES.get(key) or {"google": "Google Careers", "microsoft": "Microsoft Careers"}.get(key)
        return (f"{name} alert" if name else "Job-alert email"), None
    return {
        "email": ("Job-alert email", None),
        "manual": ("Imported", None),
        "adzuna": ("Adzuna", None),
        "jooble": ("Jooble", None),
        "himalayas": ("Himalayas", "https://himalayas.app"),
        "hn": ("HN: Who is hiring?", "https://news.ycombinator.com/submitted?id=whoishiring"),
        "rss": (f"Feed · {key}", None),
    }.get(kind, (kind.title() or "Unknown", None))


# ------------------------------------------------------------------ manual import
def safe_fetch(url: str, max_bytes: int = 2_000_000) -> tuple[str, str]:
    """Fetch a public web page, re-checking every redirect hop. Returns (final_url, visible_text)."""
    final, body, encoding = S.safe_get(url, ("html", "text"), max_bytes)
    text, _ = html_to_text(body.decode(encoding or "utf-8", errors="replace"))
    return final, text


def import_posting(
    db: Session, user: User, llm: LLM | None, url: str | None, text: str | None, company_hint: str | None
) -> JobPosting:
    page_url = url
    if url:
        page_url, text = safe_fetch(url)
        if len(text) < 300:
            raise DiscoveryError(
                "Couldn't read a job description on that page (it may need a login or JavaScript). Paste the text "
                "instead."
            )
    if not text or len(text.strip()) < 100:
        raise DiscoveryError("Paste the full job description (at least a few lines).")
    title = company = location = ""
    description = text.strip()[:20000]
    if llm:
        try:
            jd = M.JDOut.model_validate(
                complete_checked(llm, P.BASE_SYSTEM, P.jd_prompt(text, page_url), P.JD_SCHEMA, M.JDOut.model_validate,
                                 task="job page", tier="light")
            )
            title, company, location = jd.title, jd.company, jd.location
            description = jd.description or description
        except (LLMError, ValidationError) as e:
            log.warning("AI job extraction failed: %s", e)
    if not title:
        title = next((line.strip() for line in text.splitlines() if 3 < len(line.strip()) < 120), "Imported job")
    company = company or (company_hint or "").strip() or "Unknown company"
    raw = RawPosting(source="manual", title=title, company=company, location=location or None, url=page_url, description=description)
    key = dedupe_key(raw.company, raw.title, raw.location, raw.url)
    existing = db.scalar(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.dedupe_key == key))
    if existing:
        if existing.status in ("dismissed", "expired"):
            existing.status = "new"
        db.commit()
        return existing
    jp = JobPosting(
        user_id=user.id, source="manual", dedupe_key=key, url=raw.url, title=title[:300], company=company[:200],
        location=raw.location, description=description, status="new",
    )
    db.add(jp)
    keyword_scores(resume_text_for(db, user), preferences_of(db, user), [jp])
    _rank_new(db, user, preferences_of(db, user), [jp])
    db.flush()
    if llm:
        ai_rerank_one(db, user, llm, jp)
    db.commit()
    return jp


def ai_rerank_one(db: Session, user: User, llm: LLM, jp: JobPosting) -> None:
    resume = resume_text_for(db, user)
    if not resume.strip():
        return
    prefs = preferences_of(db, user)
    try:
        raw = complete_checked(llm, P.BASE_SYSTEM, P.match_prompt(resume, _pref_text(prefs), [_job_for_ai(jp)]),
                               P.MATCH_SCHEMA, M.MatchOut.model_validate, task="match")
        items = M.MatchOut.model_validate(raw).jobs
    except (LLMError, ValidationError) as e:
        log.warning("AI job scoring failed: %s", e)
        return
    if items:
        _apply_ai(jp, items[0], prefs.level)

