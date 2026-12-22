"""Start the form-filling browser for an application, and read back what it did."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..access import owned
from ..autofill import launch
from ..config import get_settings
from ..db import get_db
from ..models import Application, ResumeVersion, User
from ..owner import is_owner, require_owner
from ..ratelimit import limiter
from ..security import get_current_user, is_local

router = APIRouter(prefix="/api", tags=["apply"])


class AutofillIn(BaseModel):
    resume_id: int | None = None


@router.get("/autofill/status")
def autofill_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return {
        "enabled": get_settings().autofill_enabled,
        "playwright_installed": launch.installed(),
        "is_owner": is_owner(db, user),
        "browser": launch.browser(),
    }


@router.post("/applications/{app_id}/autofill")
def start_autofill(
    app_id: int, body: AutofillIn, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    if not get_settings().autofill_enabled:
        raise HTTPException(403, "Form autofill is turned off on this server (AUTOFILL_ENABLED=false).")
    if not is_local(request):
        # Through the public link the browser window would open on the laptop, out of reach of whoever asked.
        raise HTTPException(
            409,
            "Form filling opens its browser window on the computer that runs Job Tracker, so start it there "
            "(http://localhost:8000).",
        )
    require_owner(db, user, "Form autofill")
    limiter.check(f"autofill:{user.id}", 20, 3600)
    app = owned(db, user, Application, app_id)
    resume = owned(db, user, ResumeVersion, body.resume_id) if body.resume_id else app.resume_version
    warnings = launch.start(db, user, app, resume)
    return {
        "started": True,
        "message": "A browser window is opening at the application form. If the site asks you to sign in, do that "
        "there: the form is filled once it shows, and each later step as you reach it. Complete anything outlined "
        "in orange, click Next and Submit yourself, then mark this application as Applied.",
        "warnings": warnings,
    }


@router.get("/applications/{app_id}/autofill")
def autofill_result(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return launch.result(owned(db, user, Application, app_id))
