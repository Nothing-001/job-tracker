"""Open the form-filling browser for an application, in a process of its own (python -m app.autofill), and read back
what it did. The hand-over is a file: what to fill in goes one way, the result comes back the other."""

import importlib.util
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..blocked_sites import blocked_host
from ..config import get_settings
from ..errors import Invalid, Problem
from ..models import AIOutput, Application, ResumeVersion, User
from ..pipeline import log_event
from ..services import files
from ..user_settings import Profile, answers_of, profile_of

BACKEND_ROOT = Path(__file__).resolve().parents[2]


def installed() -> bool:
    return importlib.util.find_spec("playwright") is not None


def _channel() -> str | None:
    """Which installed browser to open; None for Playwright's own Chromium."""
    return get_settings().autofill_browser_channel or ("msedge" if sys.platform == "win32" else None)


def browser() -> str:
    return _channel() or "chromium"


def _result_file(app: Application) -> Path:
    return files.folder(app.user_id, "autofill") / f"{app.id}-result.json"


def start(db: Session, user: User, app: Application, resume: ResumeVersion | None) -> list[str]:
    """Open the job's form and fill it in. Returns what's missing, so you know what you'll have to add yourself."""
    if not app.job_url:
        raise Invalid("Add the job posting link to this application first (Edit → Job URL).")
    if blocked_host(urlsplit(app.job_url).hostname):
        raise Invalid(
            "LinkedIn, Naukri, Indeed and Glassdoor don't allow automated form filling, and accounts that use it can "
            "get restricted. Apply there yourself; the tracker still picks up their emails.")
    if not installed():
        raise Invalid("Playwright isn't installed: run  .venv\\Scripts\\python -m pip install playwright")
    pdf = files.resume_pdf(resume) if resume else None
    profile = profile_of(db, user)
    _result_file(app).unlink(missing_ok=True)
    _open_browser(app, _hand_over(db, user, app, profile, pdf))
    log_event(app, "autofill", "Opened the application form in a browser and filled it in")
    db.commit()
    return _missing(profile, pdf)


def _missing(profile: Profile, pdf: Path | None) -> list[str]:
    out = []
    if pdf is None:
        out.append("No resume PDF attached: upload or compile one on the Resumes page.")
    if not (profile.phone and profile.first_name):
        out.append("Your profile is missing basics (name/phone): fill it in under Settings → Profile.")
    return out


def _hand_over(db: Session, user: User, app: Application, profile: Profile, pdf: Path | None) -> dict:
    """Everything the browser needs: your profile, your saved answers and what the AI wrote for this application."""
    s = get_settings()
    written = db.scalars(select(AIOutput).where(AIOutput.application_id == app.id).order_by(AIOutput.id.desc())).all()
    answers = [a.model_dump() for a in answers_of(db, user)]
    answers += [
        {"question": o.input.get("question", ""), "answer": o.output.get("answer", "")}
        for o in written if o.kind == "screening_answer" and o.input.get("question") and o.output.get("answer")
    ]
    return {
        "url": app.job_url,
        "profile": profile.model_dump(),
        "answers": answers,
        "resume_pdf": str(pdf) if pdf else None,
        "cover_letter": next((o.output.get("body") for o in written if o.kind == "cover_letter"), None),
        "result_path": str(_result_file(app)),
        "profile_dir": str(s.data_path / "autofill-browser"),
        "headless": s.autofill_headless,
        "channel": _channel(),
        "executable_path": os.environ.get("JT_BROWSER_EXECUTABLE") or None,
    }


def _open_browser(app: Application, payload: dict) -> None:
    folder = files.folder(app.user_id, "autofill")
    payload_file = folder / f"{app.id}-{secrets.token_hex(6)}.json"  # the browser's process deletes it once read
    payload_file.write_text(json.dumps(payload), encoding="utf-8")
    apart: dict = {"start_new_session": True}
    if sys.platform == "win32":
        apart = {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)}
    with open(folder / "autofill.log", "a", encoding="utf-8") as log:
        try:
            subprocess.Popen([sys.executable, "-m", "app.autofill", str(payload_file)], cwd=str(BACKEND_ROOT),
                             stdout=log, stderr=log, stdin=subprocess.DEVNULL, **apart)
        except OSError as e:
            payload_file.unlink(missing_ok=True)  # it holds your profile; don't leave it lying around
            raise Problem(f"Couldn't start the browser helper: {e}") from e


def result(app: Application) -> dict:
    """What the browser filled in and what it left for you, once it's done."""
    try:
        return {"status": "done", **json.loads(_result_file(app).read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"status": "none"}
