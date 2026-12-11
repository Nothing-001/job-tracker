from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Application, ResumeVersion, RoleType, Round, RoundType, Status, User
from ..pipeline import EARLY, log_event, set_status
from ..schemas import (
    ApplicationDetail,
    ApplicationIn,
    ApplicationOut,
    ApplicationUpdate,
    RoundIn,
    RoundOut,
    RoundUpdate,
    RoundWithApp,
)
from ..security import get_current_user
from ..services import reminders
from ..user_settings import preferences_of

router = APIRouter(prefix="/api", tags=["applications"])

def _owned_app(db: Session, user: User, app_id: int) -> Application:
    app = db.get(Application, app_id, options=[selectinload(Application.rounds), selectinload(Application.events)])
    if app is None or app.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Application not found")
    return app


def _owned_round(db: Session, user: User, round_id: int) -> Round:
    r = db.get(Round, round_id)
    if r is None or r.application.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Round not found")
    return r


def _check_resume(db: Session, user: User, resume_id: int | None) -> None:
    if resume_id is None:
        return
    r = db.get(ResumeVersion, resume_id)
    if r is None or r.user_id != user.id:
        raise HTTPException(422, "resume_version_id does not belong to you")


def _to_out(app: Application, model=ApplicationOut):
    data = model.model_validate(app, from_attributes=True)
    data.resume_name = app.resume_version.name if app.resume_version else None
    data.round_count = len(app.rounds)
    return data


# ---------------- applications ----------------
@router.get("/applications", response_model=list[ApplicationOut])
def list_applications(
    status_: Status | None = Query(None, alias="status"),
    role_type: RoleType | None = None,
    q: str | None = Query(None, description="Search company, role, location"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = (
        select(Application)
        .where(Application.user_id == user.id)
        .options(selectinload(Application.rounds))
        .order_by(Application.updated_at.desc())
    )
    if status_:
        stmt = stmt.where(Application.status == status_)
    if role_type:
        stmt = stmt.where(Application.role_type == role_type)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Application.company.ilike(like), Application.role.ilike(like), Application.location.ilike(like))
        )
    return [_to_out(a) for a in db.scalars(stmt).unique().all()]


@router.post("/applications", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(body: ApplicationIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    _check_resume(db, user, body.resume_version_id)
    # A blank applied date stays blank: an application logged after the fact wasn't sent today. The form fills in
    # today's date where it's likely, and you can see and change it there.
    app = Application(user_id=user.id, **body.model_dump())
    log_event(app, "created", f"Added as {app.status.value}")
    db.add(app)
    db.commit()
    db.refresh(app)
    return _to_out(app)


class QuietOut(BaseModel):
    id: int
    company: str
    role: str
    status: Status
    last_news: date
    days: int


class SnoozeIn(BaseModel):
    days: int = Field(default=reminders.SNOOZE_DAYS, ge=1, le=120)


@router.get("/applications/quiet", response_model=list[QuietOut])
def quiet_applications(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Applications waiting on the employer with no news for a while: candidates for "ghosted"."""
    return [QuietOut(id=q.app.id, company=q.app.company, role=q.app.role, status=q.app.status, last_news=q.last_news,
                     days=q.days)
            for q in reminders.quiet_applications(db, user, preferences_of(db, user))]


@router.post("/applications/{app_id}/ghosted", response_model=ApplicationDetail)
def mark_ghosted(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _owned_app(db, user, app_id)
    set_status(app, Status.ghosted, note=" (no reply)")
    db.commit()
    return get_application(app_id, db, user)


@router.post("/applications/{app_id}/snooze", response_model=ApplicationDetail)
def snooze_quiet(app_id: int, body: SnoozeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Not yet: don't suggest marking it ghosted for `days`."""
    app = _owned_app(db, user, app_id)
    app.ghost_snooze_until = date.today() + timedelta(days=body.days)
    db.commit()
    return get_application(app_id, db, user)


@router.get("/applications/{app_id}", response_model=ApplicationDetail)
def get_application(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _to_out(_owned_app(db, user, app_id), ApplicationDetail)


@router.patch("/applications/{app_id}", response_model=ApplicationDetail)
def update_application(
    app_id: int, body: ApplicationUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    app = _owned_app(db, user, app_id)
    changes = body.model_dump(exclude_unset=True)
    if "resume_version_id" in changes:
        _check_resume(db, user, changes["resume_version_id"])
    new_status = changes.pop("status", None)
    for k, v in changes.items():
        setattr(app, k, v)
    if new_status is not None:
        set_status(app, new_status)
    db.commit()
    return _to_out(_owned_app(db, user, app_id), ApplicationDetail)


@router.delete("/applications/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_owned_app(db, user, app_id))
    db.commit()


# ---------------- rounds ----------------
@router.get("/rounds", response_model=list[RoundWithApp])
def list_rounds(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.execute(
        select(Round, Application.company, Application.role)
        .join(Application)
        .where(Application.user_id == user.id)
        .order_by(Round.scheduled_at.is_(None), Round.scheduled_at, Round.id)
    ).all()
    return [
        RoundWithApp(**RoundOut.model_validate(r).model_dump(), company=company, role=role)
        for r, company, role in rows
    ]


@router.post("/applications/{app_id}/rounds", response_model=RoundOut, status_code=status.HTTP_201_CREATED)
def add_round(app_id: int, body: RoundIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _owned_app(db, user, app_id)
    r = Round(**body.model_dump())
    app.rounds.append(r)
    label = body.title or body.round_type.value.replace("_", " ")
    log_event(app, "round", f"Round added: {label}")
    if app.status in EARLY:
        set_status(app, Status.oa if body.round_type == RoundType.oa else Status.interviewing)
    elif app.status == Status.oa and body.round_type != RoundType.oa:
        set_status(app, Status.interviewing)
    db.commit()
    db.refresh(r)
    return r


@router.patch("/rounds/{round_id}", response_model=RoundOut)
def update_round(
    round_id: int, body: RoundUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    r = _owned_round(db, user, round_id)
    changes = body.model_dump(exclude_unset=True)
    old_outcome = r.outcome
    for k, v in changes.items():
        setattr(r, k, v)
    if "outcome" in changes and r.outcome != old_outcome:
        label = r.title or r.round_type.value.replace("_", " ")
        log_event(r.application, "round", f"{label}: {r.outcome.value}")
    db.commit()
    db.refresh(r)
    return r


@router.delete("/rounds/{round_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_round(round_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_owned_round(db, user, round_id))
    db.commit()
