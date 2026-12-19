"""Storing postings: how duplicates are recognised, filling in pay a later check finds, and the two ways postings
arrive outside a check (job-alert emails and links or text you import)."""

import logging
import re

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..llm import LLM, LLMError, complete_checked
from ..models import JobPosting, User
from ..textutil import html_to_text, norm_company, norm_text
from ..user_settings import Preferences, preferences_of
from . import sources as S
from .filters import company_source, passes_filters
from .matching import ai_rerank_one, keyword_scores, resume_text_for
from .pay import parse_pay
from .ranking import score_new
from .sources import DiscoveryError, RawPosting

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ recognising the same job twice
def dedupe_key(company: str, title: str, location: str | None, url: str | None) -> str:
    key = f"{norm_company(company)}|{norm_text(title)}|{norm_text(location)}"
    if key.startswith("|") and url:
        key = "url|" + url.split("?")[0]
    return key[:400]


def url_key(url: str | None) -> str | None:
    """A link without scheme, www, query or fragment, so the same job's links compare equal."""
    if not url:
        return None
    return re.sub(r"^https?://(www\.)?", "", url.split("#")[0].split("?")[0]).rstrip("/").lower()[:500] or None


# ------------------------------------------------------------------ storing
def store(db: Session, user: User, raw: RawPosting, key: str) -> JobPosting:
    """Add a new posting (not yet flushed), trimming every field to its column."""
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


def payless(db: Session, user: User) -> dict[str, int]:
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
            if uk := url_key(url):
                out[uk] = pid
    return out


def refill_pay(db: Session, missing: dict[str, int], raw: RawPosting, *keys: str | None) -> None:
    """A posting seen again: take the pay its listing now states, if the stored copy has none or only a guess."""
    if not raw.pay:
        return
    pid = next((missing[k] for k in keys if k and k in missing), None)
    jp = db.get(JobPosting, pid) if pid else None
    if jp and (not jp.pay or (jp.pay.get("source") == "ai" and raw.pay.source == "posting")):
        jp.pay = raw.pay.as_dict()


def score(db: Session, user: User, prefs: Preferences, new: list[JobPosting]) -> None:
    """Give newly stored postings their keyword score and your ranker's score."""
    keyword_scores(resume_text_for(db, user), prefs, new)
    score_new(db, user, prefs, new)


# ------------------------------------------------------------------ job-alert emails
def add_postings(db: Session, user: User, raws: list[RawPosting], prefs: Preferences | None = None) -> list[JobPosting]:
    """Store new postings from job-alert emails (skipping duplicates and ones that fail your filters)."""
    prefs = prefs or preferences_of(db, user)
    existing = set(db.scalars(select(JobPosting.dedupe_key).where(JobPosting.user_id == user.id)))
    missing = payless(db, user)
    new: list[JobPosting] = []
    for raw in raws:
        company = company_source(raw.source)
        # Alerts are already the searches you set up, so only seniority/keyword/age filters apply to them.
        if not passes_filters(raw, prefs, company, check_location=company):
            continue
        key = dedupe_key(raw.company, raw.title, raw.location, raw.url)
        if key in existing:
            refill_pay(db, missing, raw, key)
            continue
        existing.add(key)
        new.append(store(db, user, raw, key))
    score(db, user, prefs, new)
    db.flush()
    return new


# ------------------------------------------------------------------ links and text you import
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
    score(db, user, preferences_of(db, user), [jp])
    db.flush()
    if llm:
        ai_rerank_one(db, user, llm, jp)
    db.commit()
    return jp
