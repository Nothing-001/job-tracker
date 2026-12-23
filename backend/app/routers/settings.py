from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import backup
from ..access import Db, Me
from ..config import get_settings
from ..owner import is_owner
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
    is_owner: bool
    features: dict[str, bool]


@router.get("", response_model=SettingsOut)
def read_settings(db: Db, user: Me):
    s = get_settings()
    get_user_settings(db, user)
    db.commit()  # a new account's row
    return SettingsOut(
        profile=profile_of(db, user),
        answers=answers_of(db, user),
        preferences=preferences_of(db, user),
        is_owner=is_owner(db, user),
        features={
            "gmail": s.gmail_configured,
            "google_check": bool(s.jsearch_api_key),  # Check on Google, in a job's details
            "autofill": s.autofill_enabled,
            "scheduler": s.scheduler_enabled,
        },
    )


def _with[T: BaseModel](saved: T, changes: T) -> T:
    """What was saved, with the fields a request names changed: a page that shows only some of them can't reset the rest.
    Then the whole is validated again."""
    return type(saved).model_validate(saved.model_dump() | changes.model_dump(exclude_unset=True))


@router.put("/profile", response_model=Profile)
def save_profile(body: Profile, db: Db, user: Me):
    saved = _with(profile_of(db, user), body)
    get_user_settings(db, user).profile = saved.model_dump()
    db.commit()
    return saved


@router.put("/answers", response_model=list[Answer])
def save_answers(body: Answers, db: Db, user: Me):
    get_user_settings(db, user).answers = [a.model_dump() for a in body.items]
    db.commit()
    return body.items


@router.put("/preferences", response_model=Preferences)
def save_preferences(body: Preferences, db: Db, user: Me):
    saved = _with(preferences_of(db, user), body)
    get_user_settings(db, user).preferences = saved.model_dump()
    db.commit()
    return saved


@router.get("/backups")
def backups(db: Db, user: Me):
    """The newest database copy, whether it reached the mirror folder, and whether backups are working. Owner only:
    a copy holds every account's data."""
    if not is_owner(db, user):
        raise HTTPException(403, "Only the owner's account sees the backups.")
    out = backup.status()
    open_alert = next((a for a in alerts.active(db, user) if a.kind == "backup"), None)
    out["problem"] = f"{open_alert.title}: {open_alert.detail}" if open_alert else None
    return out
