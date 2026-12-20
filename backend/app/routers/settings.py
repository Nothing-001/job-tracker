from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import backup
from ..config import get_settings
from ..db import get_db
from ..models import User
from ..owner import is_owner
from ..security import get_current_user
from ..services import alerts
from ..user_settings import (
    Answer,
    Answers,
    Preferences,
    Profile,
    answers_of,
    get_user_settings,
    preferences_of,
    profile_of,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsOut(BaseModel):
    profile: Profile
    answers: list[Answer]
    preferences: Preferences
    discovery_ran_at: datetime | None
    is_owner: bool
    features: dict[str, bool]


@router.get("", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    s = get_settings()
    us = get_user_settings(db, user)
    db.commit()
    return SettingsOut(
        profile=profile_of(db, user),
        answers=answers_of(db, user),
        preferences=preferences_of(db, user),
        discovery_ran_at=us.discovery_ran_at,
        is_owner=is_owner(db, user),
        features={
            "gmail": s.gmail_configured,
            "adzuna": bool(s.adzuna_app_id and s.adzuna_app_key),
            "jooble": bool(s.jooble_api_key),
            "jsearch": bool(s.jsearch_api_key),
            "serpapi": bool(s.serpapi_api_key),
            "autofill": s.autofill_enabled,
            "scheduler": s.scheduler_enabled,
        },
    )


@router.put("/profile", response_model=Profile)
def save_profile(body: Profile, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    get_user_settings(db, user).profile = body.model_dump()
    db.commit()
    return body


@router.put("/answers", response_model=list[Answer])
def save_answers(body: Answers, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    get_user_settings(db, user).answers = [a.model_dump() for a in body.items]
    db.commit()
    return body.items


@router.put("/preferences", response_model=Preferences)
def save_preferences(body: Preferences, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # Fields the request leaves out keep their saved values (a form that knows only some of them can't reset the
    # rest), then the whole is validated again.
    merged = {**preferences_of(db, user).model_dump(), **body.model_dump(exclude_unset=True)}
    saved = Preferences.model_validate(merged)
    get_user_settings(db, user).preferences = saved.model_dump()
    db.commit()
    return saved


@router.get("/backups")
def backups(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The newest database copy, whether it reached the mirror folder, and whether backups are working. Owner only:
    a copy holds every account's data."""
    if not is_owner(db, user):
        raise HTTPException(403, "Only the owner's account sees the backups.")
    out = backup.status()
    open_alert = next((a for a in alerts.active(db, user) if a.kind == "backup"), None)
    out["problem"] = f"{open_alert.title}: {open_alert.detail}" if open_alert else None
    return out
