"""Start the form-filling browser for an application, and read back what it did."""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .. import browser
from ..access import AnyAI, Db, Me, MyAI, owned
from ..autofill import launch
from ..config import get_settings
from ..models import Application, ResumeVersion
from ..owner import is_owner, require_owner, use_ai
from ..ratelimit import limiter
from ..security import on_this_computer
from ..services import form_answers

router = APIRouter(prefix="/api", tags=["apply"])


class AutofillIn(BaseModel):
    resume_id: int | None = None


class ApprovedIn(BaseModel):
    id: int
    answer: str = Field(min_length=1, max_length=10_000)


class Written(BaseModel):
    question: str
    answer: str
    quote: str  # the words on your resume or in your facts that back it


class AutofillOut(BaseModel):
    """How a form filling is going (autofill/runner.py)."""

    state: str  # none | looking (for the form) | waiting (for you, see note) | filled (so far) | ended (the window is closed)
    note: str = ""  # what it's waiting for
    asks: bool = False  # whether the form it has come to is really the company's (POST .../autofill/go-on says yes)
    filled: int = 0
    needs_input: list[str] = []
    left_alone: list[str] = []
    open: list[form_answers.Open] = []  # of what needs you, the questions that the AI may answer
    busy: bool = False  # the AI is at it
    tried: list[int] = []  # the questions that it has been asked, by their numbers
    drafts: list[form_answers.Draft] = []  # what it answered that waits for you: a yes or no, a number, a choice, or something to check
    trouble: str = ""  # why it couldn't answer
    written: list[Written] = []  # the long answers that it has put into the form: read them there
    ai_rule: str = ""  # what they say about AI in an application, on the form or in the job's text: then nothing goes in that the AI wrote
    by_ai: list[str] = []  # the fields with something in them that the AI wrote
    put_in: dict[str, str] = {}  # what came of the answers you approved, by the question's number: "in", or why it didn't go in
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
    if not on_this_computer(request):
        # From your phone the browser window would open on the laptop, out of your reach.
        raise HTTPException(
            409,
            "Form filling opens its browser window on the computer that runs Job Tracker, so start it there "
            "(http://localhost:8000).",
        )
    require_owner(db, user, "Form autofill")


@router.post("/applications/{app_id}/autofill")
def start_autofill(app_id: int, body: AutofillIn, request: Request, db: Db, user: Me, llm: AnyAI):
    _here(request, db, user)
    limiter.check(f"autofill:{user.id}", 20, 3600)
    app = owned(db, user, Application, app_id)
    resume = owned(db, user, ResumeVersion, body.resume_id) if body.resume_id else app.resume_version
    ai = use_ai(db, user, llm)
    message, warnings = launch.start(db, user, app, resume, writes=ai is not None)
    form_answers.follow(db, user, app, ai)
    return {"started": True, "message": message, "warnings": warnings}


@router.post("/applications/{app_id}/autofill/go-on", response_model=AutofillOut)
def go_on(app_id: int, request: Request, db: Db, user: Me):
    """The form that the window asks about is the company's, you say: it may be filled in."""
    _here(request, db, user)
    app = owned(db, user, Application, app_id)
    launch.go_on(app)
    return form_answers.state(app)


@router.post("/applications/{app_id}/autofill/drafts", response_model=AutofillOut)
def answer_the_rest(app_id: int, request: Request, db: Db, user: Me, llm: MyAI):
    """Have the AI answer what it hasn't been asked yet: it couldn't answer before, or the app was restarted meanwhile."""
    _here(request, db, user)
    app = owned(db, user, Application, app_id)
    form_answers.follow(db, user, app, llm)
    return form_answers.state(app)


@router.post("/applications/{app_id}/autofill/answers", response_model=AutofillOut)
def approve_answer(app_id: int, body: ApprovedIn, request: Request, db: Db, user: Me):
    """You've read this answer, and it may go into the form."""
    _here(request, db, user)
    app = owned(db, user, Application, app_id)
    launch.approve(db, app, body.id, body.answer)
    return form_answers.state(app)


@router.get("/applications/{app_id}/autofill", response_model=AutofillOut)
def autofill_result(app_id: int, db: Db, user: Me):
    return form_answers.state(owned(db, user, Application, app_id))
