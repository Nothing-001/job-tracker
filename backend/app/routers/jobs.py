from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, NonNegativeFloat

from ..access import AnyAI, Db, Me, MyAI, owned
from ..clock import utcnow
from ..config import get_settings
from ..errors import Invalid, NoAnswer
from ..llm import LLMError
from ..models import JobPosting
from ..owner import use_ai
from ..ratelimit import limiter
from ..schemas import ApplicationOut, Link
from ..services import listing, originals, pay_estimates, same, source_status, texts
from ..services import sources as S
from ..services.closing import check_now, set_closed
from ..services.discovery import CHECKS, run_discovery, run_review
from ..services.fetching import plan_sources
from ..services.google_match import same_job_hits
from ..services.pay import is_a_guess
from ..services.posting_view import PostingOut, posting_out
from ..services.postings import add_to_board, import_posting
from ..services.registry import STATUSES, registry
from ..user_settings import get_user_settings, preferences_of

router = APIRouter(prefix="/api/jobs", tags=["discovery"])


class PostingPage(BaseModel):
    """One page of a Discover tab. The numbers count every job on the tab, not just this page (services/listing.py)."""

    items: list[PostingOut]
    total: int
    counts: dict[str, int]
    waiting: int
    reviewed_below: int
    hidden: dict[str, int]
    pays_less: int
    by_estimate: int


@router.get("", response_model=PostingPage)
def list_postings(db: Db, user: Me, status: str = "new", q: str | None = None, origin: listing.Origin | None = None,
                  sort: listing.Sort = "match", min_score: float | Literal["yours"] = 0, min_pay: NonNegativeFloat | Literal["yours"] = 0,
                  group: listing.Group = "matches", offset: Annotated[int, Query(ge=0)] = 0,
                  limit: Annotated[int, Query(ge=1, le=500)] = 50):
    prefs = preferences_of(db, user)
    page = listing.page_of(listing.tab_to_show(db, user, prefs, status, q), prefs, group=group, origin=origin, sort=sort, offset=offset, limit=limit,
                           min_score=prefs.min_score if min_score == "yours" else min_score,
                           min_pay=prefs.min_pay if min_pay == "yours" else min_pay)
    copies = same.copies_of(db, [p for p, _ in page.rows])
    return PostingPage(items=[posting_out(p, prefs, preview=True, copies=copies[p.id]) for p, _ in page.rows], total=page.total,
                       counts=page.counts, waiting=page.waiting, reviewed_below=page.reviewed_below, hidden=page.hidden,
                       pays_less=page.pays_less, by_estimate=page.by_estimate)


def _job(db: Db, user: Me, posting_id: int) -> JobPosting:
    """The job you mean. A page from before the last check can still show a listing that is on another job's card now: what you
    press there counts for the job."""
    return same.card_of(db, owned(db, user, JobPosting, posting_id))


def _shown(db: Db, user: Me, p: JobPosting) -> PostingOut:
    return posting_out(p, preferences_of(db, user), copies=same.copies_of(db, [p])[p.id])


# ------------------------------------------------------------------ checking for new openings
@router.post("/refresh")
def refresh(db: Db, user: Me, llm: AnyAI, wait: bool = False):
    """Start a check of every source in the background (or run it to completion with ?wait=true)."""
    if not CHECKS.running(user.id):
        limiter.check(f"discover:{user.id}", 3, 600)
        mine = use_ai(db, user, llm)
        if wait:
            return run_discovery(db, user, mine).as_dict()
        CHECKS.start(db, user.id, "check", lambda own, me: run_discovery(own, me, mine))
    return JSONResponse(CHECKS.status(user.id), status_code=202)


@router.post("/review")
def review(db: Db, user: Me, llm: MyAI, limit: int = Query(12, ge=1, le=40)):
    """Have the AI review the next postings waiting for it, in the background (progress: GET /refresh)."""
    if not CHECKS.running(user.id):
        limiter.check(f"review:{user.id}", 10, 3600)
        CHECKS.start(db, user.id, "AI review", lambda own, me: run_review(own, me, llm, limit))
    return JSONResponse(CHECKS.status(user.id), status_code=202)


@router.get("/refresh")
def refresh_status(db: Db, user: Me):
    if st := CHECKS.status(user.id):
        return st
    return {"state": "idle", "finished_at": get_user_settings(db, user).discovery_ran_at, "result": None}


# ------------------------------------------------------------------ where jobs come from
@router.get("/sources")
def list_sources(db: Db, user: Me):
    return source_status.overview(db, user)


@router.get("/sources/registry")
def source_registry(db: Db, user: Me):
    """Every source the app knows of, readable or not: how it's read, its status, cost, restrictions and numbers."""
    prefs = preferences_of(db, user)
    return {**registry(db, user, prefs, get_settings(), [p.token for p in plan_sources(prefs)]), "statuses": STATUSES}


class CheckIn(BaseModel):
    source: str = Field(min_length=2, max_length=300)


@router.post("/sources/check")
def check_source(body: CheckIn, db: Db, user: Me):
    """Try a careers link or company name right away: which platform it is and what it lists today."""
    limiter.check(f"source-check:{user.id}", 20, 3600)
    return source_status.try_source(body.source, preferences_of(db, user))


# ------------------------------------------------------------------ manual import
class ImportIn(BaseModel):
    url: Link = None
    text: str | None = Field(default=None, max_length=60000)
    company: str | None = Field(default=None, max_length=200)


@router.post("/import", response_model=PostingOut)
def import_job(body: ImportIn, db: Db, user: Me, llm: AnyAI):
    limiter.check(f"import:{user.id}", 20, 3600)
    if not body.url and not body.text:
        raise HTTPException(422, "Give a link or paste the job description.")
    try:
        p = import_posting(db, user, use_ai(db, user, llm), body.url, body.text, body.company)
    except S.DiscoveryError as e:
        raise Invalid(str(e)) from e
    return _shown(db, user, p)


class PostingUpdate(BaseModel):
    status: Literal["new", "saved", "dismissed"]


@router.get("/{posting_id}", response_model=PostingOut)
def get_posting(posting_id: int, db: Db, user: Me):
    """One posting with its whole description (lists send only the opening)."""
    return _shown(db, user, _job(db, user, posting_id))


@router.post("/{posting_id}/description", response_model=PostingOut)
def read_description(posting_id: int, db: Db, user: Me, llm: AnyAI):
    """One posting that was stored without its description, read from its own site now that you've opened it."""
    limiter.check(f"description:{user.id}", 120, 3600)
    p = _job(db, user, posting_id)
    texts.read_now(db, user, p, use_ai(db, user, llm))
    return _shown(db, user, p)


@router.post("/{posting_id}/original", response_model=PostingOut)
def find_original(posting_id: int, db: Db, user: Me, llm: AnyAI):
    """The company's own posting of a job that was found on somebody else's page, looked for now that you've opened it: its
    twin_url in the answer, when there is one."""
    limiter.check(f"original:{user.id}", 120, 3600)
    p = _job(db, user, posting_id)
    originals.find(db, user, p, use_ai(db, user, llm))
    return _shown(db, user, p)


@router.patch("/{posting_id}", response_model=PostingOut)
def update_posting(posting_id: int, body: PostingUpdate, db: Db, user: Me):
    p = _job(db, user, posting_id)
    if p.status == "added":
        raise HTTPException(422, "Already in your pipeline")
    p.status = body.status
    p.dismissed_at = utcnow() if body.status == "dismissed" else None
    db.commit()
    return _shown(db, user, p)


@router.post("/{posting_id}/apart", response_model=PostingOut)
def set_apart(posting_id: int, db: Db, user: Me):
    """You see that a listing on another job's card is a job of its own: it goes back to New, and stays apart."""
    p = owned(db, user, JobPosting, posting_id)
    same.set_apart(db, p)
    db.commit()
    return _shown(db, user, p)


class ClosedIn(BaseModel):
    closed: bool


@router.put("/{posting_id}/closed", response_model=PostingOut)
def mark_closed(posting_id: int, body: ClosedIn, db: Db, user: Me):
    """You saw that the job no longer takes applications (closed), or that it still does (then checks don't close it
    again). Unlike Dismiss, this says nothing about whether you'd like the job, so the ranking doesn't learn from it."""
    p = _job(db, user, posting_id)
    set_closed(p, body.closed)
    db.commit()
    return _shown(db, user, p)


class StillOpenOut(BaseModel):
    answer: str  # open | gone | unclear | unsupported
    where: str | None  # where it was asked, e.g. "Qualcomm's careers site"
    posting: PostingOut


@router.post("/{posting_id}/still-open", response_model=StillOpenOut)
def still_open_now(posting_id: int, db: Db, user: Me):
    """Ask the job's own site (or, for a job from an alert email, the same job on the company's site) whether it's
    still up, right now. Through the same polite client as the checks, so robots.txt and pacing apply."""
    limiter.check(f"still-open:{user.id}", 30, 3600)
    p = _job(db, user, posting_id)
    answer, where = check_now(p)
    db.commit()
    return StillOpenOut(answer=answer, where=where, posting=_shown(db, user, p))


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
def google_check(posting_id: int, db: Db, user: Me):
    """Is this job listed on Google for Jobs, and where from? One JSearch search, only when you press the button.
    It changes nothing about the job: a miss on Google is weak evidence, so it never closes anything."""
    limiter.check(f"google-check:{user.id}", 20, 3600)
    p = _job(db, user, posting_id)
    try:
        jobs = S.google_lookup(p.title, p.company or "", p.location)
    except S.DiscoveryError as e:
        raise NoAnswer(str(e)) from None
    hits = [GoogleHit(**h) for h in same_job_hits(p.title, p.company or "", jobs)]
    return GoogleCheckOut(answer="listed" if hits else "not_listed", hits=hits)


@router.post("/{posting_id}/add", response_model=ApplicationOut)
def add_to_pipeline(posting_id: int, db: Db, user: Me):
    p = _job(db, user, posting_id)
    originals.find(db, user, p, keep_review=True)
    texts.try_now(db, user, p)
    return ApplicationOut.model_validate(add_to_board(db, p, preferences_of(db, user)))


@router.post("/{posting_id}/pay", response_model=PostingOut)
def estimate_posting_pay(posting_id: int, db: Db, user: Me, llm: MyAI):
    """An AI estimate of the pay range, for a posting that states none. Stated pay is never replaced, nor yours."""
    p = _job(db, user, posting_id)
    if is_a_guess(p.pay):
        try:
            found = pay_estimates.estimate(db, user, llm, [p])
        except LLMError:
            raise NoAnswer("The AI couldn't estimate pay right now. Try again in a minute.") from None
        if not found:
            raise Invalid("The AI couldn't make a reasonable estimate for this job (the company or role is too unclear).")
        db.commit()
    return _shown(db, user, p)


class PayIn(BaseModel):
    text: str = Field(max_length=200)  # "18-22 LPA", "40,000 a month"; empty takes yours back


@router.put("/{posting_id}/pay", response_model=PostingOut)
def enter_pay(posting_id: int, body: PayIn, db: Db, user: Me):
    """What you know a job pays, from campus placements say. It counts as real pay when the company's other jobs are
    estimated."""
    p = _job(db, user, posting_id)
    pay_estimates.enter(db, user, p, body.text)
    db.commit()
    return _shown(db, user, p)
