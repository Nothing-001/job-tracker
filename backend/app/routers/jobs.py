from datetime import datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from ..config import get_settings
from ..db import get_db
from ..llm import LLM, LLMError, get_llm
from ..models import Application, JobPosting, Status, User
from ..pipeline import guess_role_type, log_event
from ..ratelimit import limiter
from ..schemas import ApplicationOut, http_url
from ..security import get_current_user
from ..services import catalog
from ..services import sources as S
from ..services.closing import check_now, set_closed
from ..services.discovery import DiscoveryBusy, discovery_status, run_discovery, start_discovery, start_review
from ..services.fetching import DETECT_VERSION, plan_sources, search_terms
from ..services.filters import DROP_REASONS, fits_settings, is_unverified, origin_of, posting_visible, unverified_days
from ..services.fit import over_level, stated_years
from ..services.google_match import same_job_hits
from ..services.matching import capped_ai, display_score, estimate_pay, place_penalty
from ..services.postings import import_posting
from ..services.registry import BOARDS, STATUSES, registry
from ..services.source_labels import ALERT_PLATFORMS, alert_coverage, source_label
from ..services.sources import DiscoveryError
from ..user_settings import Preferences, get_user_settings, preferences_of
from .ai import require_ai_access, use_ai

router = APIRouter(prefix="/api/jobs", tags=["discovery"])


class PostingOut(BaseModel):
    id: int
    source: str
    source_label: str
    source_link: str | None
    origin: str  # "company" (its own careers site), "alerts" (a job-alert email) or "boards" (a job board or feed)
    url: str | None
    title: str
    company: str
    location: str | None
    description: str | None
    posted_at: datetime | None
    fetched_at: datetime
    keyword_score: float
    ai_score: int | None
    ai_summary: str | None
    ai_reasons: list
    ai_gaps: list
    # Pay range: {min, max, currency, period, source: posting|adzuna|ai, confidence, note}; None when unknown.
    pay: dict | None = None
    status: str
    application_id: int | None
    score: float
    experience_years: int | None = None  # years of experience the description asks for, when it says
    # False when description is only its opening (lists send that); GET /api/jobs/{id} has the whole text.
    description_full: bool = True
    # It asks for more experience than your level: the AI doesn't review it (its score would be capped anyway).
    over_level: bool = False
    label: int | None = None  # your rating on the Rate tab: 2 good, 1 maybe, 0 no
    semantic_sim: float | None = None  # how close its meaning is to your resume (-1..1), when measured
    # When the job was taken down: closed_by "check" (a check saw it go) or "you" (marked closed); see closing.py.
    closed_at: datetime | None = None
    closed_by: str | None = None
    seen_at: datetime | None = None  # when a check last found it listed
    unverified_days: int = 0  # days since a check last confirmed it was open (0 to a few when its site is being read)
    outside_cities: bool = False  # tracking all of India: it's in a place that isn't one of your cities (scored lower)
    twin_url: str | None = None  # a job from an alert email: the same job on the company's own site, which checks follow


_COMPUTED = {"score", "source_label", "source_link", "origin", "experience_years", "over_level", "description_full",
             "unverified_days", "outside_cities"}
PREVIEW_CHARS = 700  # a list row shows a few lines; the full description loads when you open it


def _out(p: JobPosting, level: str | None = None, preview: bool = False, prefs: Preferences | None = None) -> PostingOut:
    """A posting as the UI shows it. With your level, an AI score for a job above it is shown capped; with your
    preferences, a job outside your cities (when you track all of India) is scored lower and marked. preview sends
    only the description's opening, which keeps the list small on a phone."""
    if level is None and prefs is not None:
        level = prefs.level
    label, link = source_label(p.source)
    ai, gaps = capped_ai(p, level)
    fields = {f: getattr(p, f) for f in PostingOut.model_fields if f not in _COMPUTED}
    fields.update(ai_score=ai, ai_gaps=gaps)
    desc, full = p.description, True
    if preview and desc and len(desc) > PREVIEW_CHARS:
        cut = desc.rfind(" ", 0, PREVIEW_CHARS)
        desc, full = desc[: cut if cut > PREVIEW_CHARS // 2 else PREVIEW_CHARS].rstrip() + "…", False
    fields["description"] = desc
    years = stated_years(p.description)
    return PostingOut(
        **fields,
        score=display_score(p, level, prefs),
        outside_cities=place_penalty(p, prefs) > 0,
        source_label=label,
        source_link=link,
        origin=origin_of(p.source),
        experience_years=years,
        over_level=level is not None and over_level(years, level),
        description_full=full,
        unverified_days=unverified_days(p),
    )


def _owned(db: Session, user: User, posting_id: int) -> JobPosting:
    p = db.get(JobPosting, posting_id)
    if p is None or p.user_id != user.id:
        raise HTTPException(404, "Posting not found")
    return p


@router.get("", response_model=list[PostingOut])
def list_postings(
    status: str = "new",
    min_score: float = 0,
    q: str | None = None,
    source: str | None = Query(None, max_length=60, description="Only postings whose source starts with this, e.g. 'alert' or 'workday'"),
    limit: int = Query(200, le=500),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(JobPosting).where(JobPosting.user_id == user.id)
    if status == "closed":  # taken down, wherever you'd put them, except ones you dismissed
        stmt = stmt.where(JobPosting.closed_at.is_not(None), JobPosting.status.not_in(("dismissed", "expired")))
    elif status != "all":
        stmt = stmt.where(JobPosting.status == ("new" if status == "unverified" else status))
        if status in ("new", "unverified"):
            stmt = stmt.where(JobPosting.closed_at.is_(None))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(JobPosting.title.ilike(like) | JobPosting.company.ilike(like) | JobPosting.location.ilike(like))
    if source:
        stmt = stmt.where(JobPosting.source.startswith(source.strip(), autoescape=True))
    rows = list(db.scalars(stmt.order_by(JobPosting.fetched_at.desc()).limit(2000)))
    prefs = preferences_of(db, user)
    if status == "new":  # follow your current settings: postings that no longer fit them (or went stale) drop off
        rows = [p for p in rows if posting_visible(p, prefs)]
    elif status == "unverified":  # fit your settings, but no check has confirmed them lately (their site isn't read)
        rows = [p for p in rows if fits_settings(p, prefs) and is_unverified(p)]
    scored = [(p, display_score(p, prefs.level, prefs)) for p in rows]
    scored = [(p, sc) for p, sc in scored if sc >= min_score]
    scored.sort(key=lambda x: (-x[1], x[0].id))
    return [_out(p, preview=True, prefs=prefs) for p, _ in scored[:limit]]


@router.get("/count")
def count_postings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The sidebar badge: new postings that fit your settings, and how many reach your minimum score."""
    prefs = preferences_of(db, user)
    rows = db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status == "new", JobPosting.closed_at.is_(None)))
    visible = [p for p in rows if posting_visible(p, prefs)]
    return {"new": len(visible), "strong": sum(display_score(p, prefs.level, prefs) >= prefs.min_score for p in visible)}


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
    s = get_settings()
    prefs = preferences_of(db, user)
    report = get_user_settings(db, user).discovery_report or {}
    resolved = report.get("resolved") or {}
    by_token = {r.get("token"): r for r in report.get("sources") or []}
    selected = set(prefs.companies)

    def status_of(tokens: list[str], portal: str | None = None) -> list[dict]:
        out = []
        for t in tokens:
            r = by_token.get(t) or {}
            entry = resolved.get(t) or {}
            found = entry.get("to") if t.startswith("auto:") and entry.get("v") == DETECT_VERSION else None
            out.append({
                "token": t, "platform": S.platform_name(found or t), "board": S.board_label(found or t),
                "careers_url": S.careers_page(found or t) or portal,
                "ok": r.get("ok"), "fetched": r.get("fetched"), "kept": r.get("kept"), "error": r.get("error"),
                "skipped": r.get("skipped"), "resolved": found, "note": r.get("note"), "dropped": r.get("dropped") or {},
                "unreachable": bool(r.get("unreachable")),
            })
        return out

    companies = []
    for c in catalog.CATALOG:
        portal = catalog.portal_of(c)
        companies.append({
            "id": c.id, "name": c.name, "group": c.group, "hubs": list(c.hubs), "automatic": bool(c.sources),
            "portal": portal, "note": c.note, "default": c.default, "selected": c.id in selected, "new": catalog.is_new(c),
            "sources": status_of(list(c.sources), portal),
        })
    custom = []
    for t in prefs.career_sites:
        comp = catalog.BY_TOKEN.get(t)
        custom.append({"label": comp.name if comp else t.split(":", 1)[-1], **status_of([t])[0]})
    boards = []
    for b in BOARDS:
        r = by_token.get(b.id) or {}
        boards.append({
            "id": b.id, "name": b.name, "enabled": b.enabled(prefs), "configured": b.configured(s), "setup": b.setup,
            "remote_only": b.remote_only, "ok": r.get("ok"), "fetched": r.get("fetched"), "kept": r.get("kept"),
            "error": r.get("error"), "dropped": r.get("dropped") or {},
        })
    feeds = []
    for url in prefs.rss_feeds:
        r = by_token.get(f"rss:{url}") or {}
        feeds.append({"url": url, "ok": r.get("ok"), "fetched": r.get("fetched"), "kept": r.get("kept"), "error": r.get("error"),
                      "skipped": r.get("skipped")})
    coverage = alert_coverage(db, user.id)
    return {
        "groups": [{"id": g, "name": n} for g, n in catalog.GROUPS],
        "companies": companies,
        "custom": custom,
        "boards": boards,
        "feeds": feeds,
        "alerts": [
            {"id": pid, "name": name, "setup_url": url, **{"emails": 0, "jobs": 0, "last_email": None, **coverage.get(pid, {})}}
            for pid, name, _, url in ALERT_PLATFORMS
        ],
        "last_run": _last_run(report),
        "planned": len(plan_sources(prefs)),
        "drop_reasons": DROP_REASONS,
    }


@router.get("/sources/registry")
def source_registry(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Every source the app knows of, readable or not: how it's read, its status, cost, restrictions and numbers."""
    prefs = preferences_of(db, user)
    return {**registry(db, user, prefs, get_settings(), [p.token for p in plan_sources(prefs)]), "statuses": STATUSES}


def _last_run(report: dict) -> dict | None:
    """The last check in numbers. Companies with no public job feed aren't counted as read or as failed."""
    if not report:
        return None
    runs = report.get("sources") or []
    out = {k: report.get(k) for k in ("ran_at", "seconds", "fetched", "added", "ai_scored", "closing")}
    out.update(
        read=sum(1 for r in runs if r.get("ok")),
        no_feed=sum(1 for r in runs if r.get("skipped") == "no_feed"),
        opted_out=sum(1 for r in runs if r.get("skipped") == "robots"),
        failed=sum(1 for r in runs if not r.get("ok") and not r.get("skipped")),
        bot_checks=sum(1 for r in runs if not r.get("ok") and "answered with a bot check" in (r.get("error") or "")),
    )
    return out


class CheckIn(BaseModel):
    source: str = Field(min_length=2, max_length=300)


@router.post("/sources/check")
def check_source(body: CheckIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Try a careers link or company name right away: which platform it is and what it lists today."""
    limiter.check(f"source-check:{user.id}", 20, 3600)
    try:
        token = S.parse_source(body.source)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    try:
        found = S.detect(token.split(":", 1)[1]) if token.startswith("auto:") else token
        if found:
            comp = catalog.BY_TOKEN.get(found)
            raws = S.fetch_token(found, comp.name if comp else None, search_terms(preferences_of(db, user)))
    except DiscoveryError as e:  # includes "the site's robots.txt says no"
        raise HTTPException(422, str(e)) from e
    except httpx.HTTPError:
        raise HTTPException(502, "Couldn't reach that careers site right now.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(502, "That careers site answered with data in an unexpected format.") from None
    if not found:
        raise HTTPException(
            404, "Couldn't find that company on Greenhouse, Lever, Ashby, Workable or SmartRecruiters. Paste a link to "
            "one of its job postings instead."
        )
    india = [r for r in raws if S.is_indian(r.location) or r.india_checked]
    return {
        "token": token,
        "resolved": found if found != token else None,
        "platform": S.platform_name(found),
        "company": (raws[0].company if raws else None),
        "careers_url": S.careers_page(found),
        "fetched": len(raws),
        "in_india": len(india),
        "sample": [{"title": r.title, "location": r.location} for r in (india or raws)[:5]],
    }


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
    return _out(p)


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
    return _out(_owned(db, user, posting_id), prefs=preferences_of(db, user))


@router.patch("/{posting_id}", response_model=PostingOut)
def update_posting(posting_id: int, body: PostingUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = _owned(db, user, posting_id)
    if p.status == "added":
        raise HTTPException(422, "Already in your pipeline")
    p.status = body.status
    db.commit()
    return _out(p)


class ClosedIn(BaseModel):
    closed: bool


@router.put("/{posting_id}/closed", response_model=PostingOut)
def mark_closed(posting_id: int, body: ClosedIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """You saw that the job no longer takes applications (closed), or that it still does (then checks don't close it
    again). Unlike Dismiss, this says nothing about whether you'd like the job, so the ranking doesn't learn from it."""
    p = _owned(db, user, posting_id)
    set_closed(p, body.closed)
    db.commit()
    return _out(p, prefs=preferences_of(db, user))


class StillOpenOut(BaseModel):
    answer: str  # open | gone | unclear | unsupported
    where: str | None  # where it was asked, e.g. "Qualcomm's careers site"
    posting: PostingOut


@router.post("/{posting_id}/still-open", response_model=StillOpenOut)
def still_open_now(posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Ask the job's own site (or, for a job from an alert email, the same job on the company's site) whether it's
    still up, right now. Through the same polite client as the checks, so robots.txt and pacing apply."""
    limiter.check(f"still-open:{user.id}", 30, 3600)
    p = _owned(db, user, posting_id)
    answer, where = check_now(p)
    db.commit()
    return StillOpenOut(answer=answer, where=where, posting=_out(p, prefs=preferences_of(db, user)))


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
    p = _owned(db, user, posting_id)
    try:
        jobs = S.google_lookup(p.title, p.company or "", p.location)
    except S.DiscoveryError as e:
        raise HTTPException(status_code=502, detail=str(e)) from None
    hits = [GoogleHit(**h) for h in same_job_hits(p.title, p.company or "", jobs)]
    return GoogleCheckOut(answer="listed" if hits else "not_listed", hits=hits)


_APP_SOURCES = ("greenhouse", "lever", "workday", "linkedin", "naukri", "wellfound", "instahyre", "unstop", "email")


def _app_source(source: str) -> str:
    """The Board's "where from" for a posting: the platform when the Board names it, else "company_site" for any
    company careers site and "discover" for the rest."""
    kind, _, key = source.partition(":")
    name = key if kind == "alert" else kind
    if name in _APP_SOURCES:
        return name
    return "company_site" if kind in S.PLATFORMS else "discover"


@router.post("/{posting_id}/add", response_model=ApplicationOut)
def add_to_pipeline(posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    p = _owned(db, user, posting_id)
    if p.application_id:
        app = db.get(Application, p.application_id)
        if app:
            return ApplicationOut.model_validate(app)
    app = Application(
        user_id=user.id,
        company=p.company or "Unknown company",
        role=p.title,
        role_type=guess_role_type(p.title),
        location=p.location,
        source=_app_source(p.source),
        job_url=p.url,
        jd_text=p.description,
        status=Status.wishlist,
        notes=(f"Match {round(p.ai_score if p.ai_score is not None else p.keyword_score)}/100. {p.ai_summary or ''}").strip(),
        events=[],
    )
    log_event(app, "created", "Added from Discover")
    db.add(app)
    db.flush()
    p.status, p.application_id = "added", app.id
    db.commit()
    db.refresh(app)
    return ApplicationOut.model_validate(app)


@router.post("/{posting_id}/pay", response_model=PostingOut)
def estimate_posting_pay(
    posting_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    """An AI estimate of the pay range, for a posting that states none. Stated pay is never replaced."""
    p = _owned(db, user, posting_id)
    if p.pay and p.pay.get("source") != "ai":
        return _out(p)
    try:
        found = estimate_pay(db, user, llm, p)
    except (LLMError, ValidationError):
        raise HTTPException(502, "The AI couldn't estimate pay right now. Try again in a minute.") from None
    if not found:
        raise HTTPException(422, "The AI couldn't make a reasonable estimate for this job (the company or role is too unclear).")
    db.commit()
    return _out(p)
