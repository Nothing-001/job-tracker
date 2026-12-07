from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import User
from ..owner import is_owner
from ..security import get_current_user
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
    get_user_settings(db, user).preferences = body.model_dump()
    db.commit()
    return body
