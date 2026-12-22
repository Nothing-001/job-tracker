from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy.orm import Session, sessionmaker

from ..access import owned, require_ai_access
from ..config import get_settings
from ..db import get_db
from ..llm import LLM, LLMError, get_llm
from ..models import JobPosting, User
from ..owner import use_ai
from ..ratelimit import limiter
from ..schemas import ApplicationOut, http_url
from ..security import get_current_user
from ..services import listing, source_status
from ..services import sources as S
from ..services.closing import check_now, set_closed
from ..services.discovery import DiscoveryBusy, discovery_status, run_discovery, start_discovery, start_review
from ..services.fetching import plan_sources
from ..services.google_match import same_job_hits
from ..services.matching import estimate_pay
from ..services.posting_view import PostingOut, posting_out
from ..services.postings import add_to_board, import_posting
from ..services.registry import STATUSES, registry
from ..services.sources import DiscoveryError
from ..user_settings import get_user_settings, preferences_of

router = APIRouter(prefix="/api/jobs", tags=["discovery"])


class PostingPage(BaseModel):
    """One page of a Discover tab. The numbers count every job on the tab, not just this page (services/listing.py)."""

    items: list[PostingOut]
    total: int
    counts: dict[str, int]
    waiting: int
    reviewed_below: int


@router.get("", response_model=PostingPage)
def list_postings(
    status: str = "new",
    q: str | None = None,
    origin: listing.Origin | None = None,
    sort: listing.Sort = "match",
    min_score: float = 0,
    group: listing.Group = "matches",
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    prefs = preferences_of(db, user)
    page = listing.page_of(listing.on_tab(db, user, prefs, status, q), prefs, min_score=min_score, group=group,
                           origin=origin, sort=sort, offset=offset, limit=limit)
    return PostingPage(items=[posting_out(p, prefs, preview=True) for p, _ in page.rows], total=page.total, counts=page.counts,
                       waiting=page.waiting, reviewed_below=page.reviewed_below)


@router.get("/count")
def count_postings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The sidebar badge: how many jobs Discover's New tab has, and how many of them reach your minimum score."""
    prefs = preferences_of(db, user)
    rows = listing.on_tab(db, user, prefs)
    return {"new": len(rows), "strong": sum(score >= prefs.min_score for _, score in rows)}


# ------------------------------------------------------------------ checking for new openings
@router.post("/refresh")
def refresh(
    wait: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(get_llm),
):
    """Start a check of every source in the background (or run it to completion with ?wait=true)."""
    running = discovery_status(user.id)
    if running and running.get("state") == "running":
        return JSONResponse(running, status_code=202)
    limiter.check(f"discover:{user.id}", 3, 600)
    use_llm = use_ai(db, user, llm)
    if wait:
        try:
            return run_discovery(db, user, use_llm).as_dict()
        except DiscoveryBusy as e:
            raise HTTPException(409, str(e)) from e
    factory = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    status, _ = start_discovery(factory, user.id, use_llm)
    return JSONResponse(status, status_code=202)


@router.post("/review")
def review(
    limit: int = Query(12, ge=1, le=40),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    """Have the AI review the next postings waiting for it, in the background (progress: GET /refresh)."""
    running = discovery_status(user.id)
    if running and running.get("state") == "running":
        return JSONResponse(running, status_code=202)
    limiter.check(f"review:{user.id}", 10, 3600)
    factory = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    status, _ = start_review(factory, user.id, llm, limit)
    return JSONResponse(status, status_code=202)


@router.get("/refresh")
def refresh_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    st = discovery_status(user.id)
    if st:
        return st
    report = get_user_settings(db, user).discovery_report or {}
    return {"state": "idle", "finished_at": report.get("ran_at"), "result": None}


# ------------------------------------------------------------------ where jobs come from
@router.get("/sources")
def list_sources(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return source_status.overview(db, user)


@router.get("/sources/registry")
def source_registry(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every source the app knows of, readable or not: how it's read, its status, cost, restrictions and numbers."""
    prefs = preferences_of(db, user)
    return {**registry(db, user, prefs, get_settings(), [p.token for p in plan_sources(prefs)]), "statuses": STATUSES}


class CheckIn(BaseModel):
    source: str = Field(min_length=2, max_length=300)


@router.post("/sources/check")
def check_source(body: CheckIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Try a careers link or company name right away: which platform it is and what it lists today."""
    limiter.check(f"source-check:{user.id}", 20, 3600)
    return source_status.try_source(body.source, preferences_of(db, user))


# ------------------------------------------------------------------ manual import
class ImportIn(BaseModel):
    url: str | None = None
    text: str | None = Field(default=None, max_length=60000)
    company: str | None = Field(default=None, max_length=200)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return http_url(v)


@router.post("/import", response_model=PostingOut)
def import_job(body: ImportIn, db: Session = Depends(get_db), user: User = Depends(get_current_user), llm: LLM = Depends(get_llm)):
    limiter.check(f"import:{user.id}", 20, 3600)
    if not body.url and not body.text:
        raise HTTPException(422, "Give a link or paste the job description.")
    try:
        p = import_posting(db, user, use_ai(db, user, llm), body.url, body.text, body.company)
    except DiscoveryError as e:
        raise HTTPException(422, str(e)) from e
    return posting_out(p, preferences_of(db, user))


class PostingUpdate(BaseModel):
    status: str

    @field_validator("status")
    @classmethod
    def _status(cls, v: str) -> str:
        if v not in ("new", "saved", "dismissed"):
            raise ValueError("status must be new, saved or dismissed")
        return v


@router.get("/{posting_id}", response_model=PostingOut)
def get_posting(posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """One posting with its whole description (lists send only the opening)."""
    return posting_out(owned(db, user, JobPosting, posting_id), preferences_of(db, user))


@router.patch("/{posting_id}", response_model=PostingOut)
def update_posting(posting_id: int, body: PostingUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = owned(db, user, JobPosting, posting_id)
    if p.status == "added":
        raise HTTPException(422, "Already in your pipeline")
    p.status = body.status
    db.commit()
    return posting_out(p, preferences_of(db, user))


class ClosedIn(BaseModel):
    closed: bool


@router.put("/{posting_id}/closed", response_model=PostingOut)
def mark_closed(posting_id: int, body: ClosedIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """You saw that the job no longer takes applications (closed), or that it still does (then checks don't close it
    again). Unlike Dismiss, this says nothing about whether you'd like the job, so the ranking doesn't learn from it."""
    p = owned(db, user, JobPosting, posting_id)
    set_closed(p, body.closed)
    db.commit()
    return posting_out(p, preferences_of(db, user))


class StillOpenOut(BaseModel):
    answer: str  # open | gone | unclear | unsupported
    where: str | None  # where it was asked, e.g. "Qualcomm's careers site"
    posting: PostingOut


@router.post("/{posting_id}/still-open", response_model=StillOpenOut)
def still_open_now(posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Ask the job's own site (or, for a job from an alert email, the same job on the company's site) whether it's
    still up, right now. Through the same polite client as the checks, so robots.txt and pacing apply."""
    limiter.check(f"still-open:{user.id}", 30, 3600)
    p = owned(db, user, JobPosting, posting_id)
    answer, where = check_now(p)
    db.commit()
    return StillOpenOut(answer=answer, where=where, posting=posting_out(p, preferences_of(db, user)))


class GoogleHit(BaseModel):
    title: str
    company: str
    location: str | None
    publisher: str | None  # who Google got it from: the company's site, LinkedIn, Naukri...
    link: str | None
    direct: bool  # the link goes to the employer's own application page
    posted: str | None


class GoogleCheckOut(BaseModel):
    answer: str  # listed | not_listed
    hits: list[GoogleHit]


@router.post("/{posting_id}/google-check", response_model=GoogleCheckOut)
def google_check(posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Is this job listed on Google for Jobs, and where from? One JSearch search, only when you press the button.
    It changes nothing about the job: a miss on Google is weak evidence, so it never closes anything."""
    limiter.check(f"google-check:{user.id}", 20, 3600)
    p = owned(db, user, JobPosting, posting_id)
    try:
        jobs = S.google_lookup(p.title, p.company or "", p.location)
    except S.DiscoveryError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    hits = [GoogleHit(**h) for h in same_job_hits(p.title, p.company or "", jobs)]
    return GoogleCheckOut(answer="listed" if hits else "not_listed", hits=hits)


@router.post("/{posting_id}/add", response_model=ApplicationOut)
def add_to_pipeline(posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = owned(db, user, JobPosting, posting_id)
    return ApplicationOut.model_validate(add_to_board(db, p, preferences_of(db, user)))


@router.post("/{posting_id}/pay", response_model=PostingOut)
def estimate_posting_pay(
    posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    """An AI estimate of the pay range, for a posting that states none. Stated pay is never replaced."""
    p = owned(db, user, JobPosting, posting_id)
    prefs = preferences_of(db, user)
    if p.pay and p.pay.get("source") != "ai":
        return posting_out(p, prefs)
    try:
        found = estimate_pay(db, user, llm, p)
    except (LLMError, ValidationError):
        raise HTTPException(502, "The AI couldn't estimate pay right now. Try again in a minute.") from None
    if not found:
        raise HTTPException(422, "The AI couldn't make a reasonable estimate for this job (the company or role is too unclear).")
    db.commit()
    return posting_out(p, prefs)
