"""Start the form-filling browser for an application, and read back what it did."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from .. import browser
from ..access import Db, Me, owned
from ..autofill import launch
from ..config import get_settings
from ..models import Application, ResumeVersion
from ..owner import is_owner, require_owner
from ..ratelimit import limiter
from ..security import is_local

router = APIRouter(prefix="/api", tags=["apply"])


class AutofillIn(BaseModel):
    resume_id: int | None = None


class AutofillOut(BaseModel):
    """How a form filling is going (autofill/runner.py)."""

    state: str  # none | looking (for the form) | waiting (for you, see note) | filled (so far) | ended (the window is closed)
    note: str = ""  # what it's waiting for
    asks: bool = False  # whether the form it has come to is really the company's (POST .../autofill/go-on says yes)
    filled: int = 0
    needs_input: list[str] = []
    left_alone: list[str] = []
    posting_url: str | None = None  # the company's own posting, when the job's link led to a page that only lists it
    open_url: str | None = None  # where you can go on in your own browser: a site it doesn't open (LinkedIn), or that doesn't let it in
    error: str | None = None


@router.get("/autofill/status")
def autofill_status(db: Db, user: Me):
    return {
        "enabled": get_settings().autofill_enabled,
        "playwright_installed": browser.installed(),
        "is_owner": is_owner(db, user),
        "browser": browser.channel() or "chromium",
    }


def _here(request: Request, db: Db, user: Me) -> None:
    """Only you, and only on this computer."""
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


@router.post("/applications/{app_id}/autofill")
def start_autofill(app_id: int, body: AutofillIn, request: Request, db: Db, user: Me):
    _here(request, db, user)
    limiter.check(f"autofill:{user.id}", 20, 3600)
    app = owned(db, user, Application, app_id)
    resume = owned(db, user, ResumeVersion, body.resume_id) if body.resume_id else app.resume_version
    message, warnings = launch.start(db, user, app, resume)
    return {"started": True, "message": message, "warnings": warnings}


@router.post("/applications/{app_id}/autofill/go-on", response_model=AutofillOut)
def go_on(app_id: int, request: Request, db: Db, user: Me):
    """The form that the window asks about is the company's, you say: it may be filled in."""
    _here(request, db, user)
    return launch.go_on(owned(db, user, Application, app_id))


@router.get("/applications/{app_id}/autofill", response_model=AutofillOut)
def autofill_result(app_id: int, db: Db, user: Me):
    return launch.result(owned(db, user, Application, app_id))
