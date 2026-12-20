"""Start the form-filling browser for an application, and read back what it did."""

import importlib.util
import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..blocked_sites import blocked_host
from ..config import get_settings
from ..db import get_db
from ..models import AIOutput, User
from ..owner import require_owner
from ..pipeline import log_event
from ..ratelimit import limiter
from ..security import get_current_user, is_local
from ..user_settings import answers_of, profile_of
from .applications import _owned_app
from .resumes import get_owned_resume, pdf_file

router = APIRouter(prefix="/api", tags=["apply"])
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class AutofillIn(BaseModel):
    resume_id: int | None = None


def _dir(user_id: int) -> Path:
    d = get_settings().data_path / "users" / str(user_id) / "autofill"
    d.mkdir(parents=True, exist_ok=True)
    return d


@router.get("/autofill/status")
def autofill_status(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    from ..owner import is_owner

    s = get_settings()
    return {
        "enabled": s.autofill_enabled,
        "playwright_installed": importlib.util.find_spec("playwright") is not None,
        "is_owner": is_owner(db, user),
        "browser": s.autofill_browser_channel or ("msedge" if sys.platform == "win32" else "chromium"),
    }


@router.post("/applications/{app_id}/autofill")
def start_autofill(
    app_id: int, body: AutofillIn, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    s = get_settings()
    if not s.autofill_enabled:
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
    app = _owned_app(db, user, app_id)
    if not app.job_url:
        raise HTTPException(422, "Add the job posting link to this application first (Edit → Job URL).")
    if blocked_host(urlsplit(app.job_url).hostname):
        raise HTTPException(
            422,
            "LinkedIn, Naukri, Indeed and Glassdoor don't allow automated form filling, and accounts that use it can "
            "get restricted. Apply there yourself; the tracker still picks up their emails.",
        )
    if importlib.util.find_spec("playwright") is None:
        raise HTTPException(422, "Playwright isn't installed: run  .venv\\Scripts\\python -m pip install playwright")

    warnings: list[str] = []
    resume = get_owned_resume(db, user, body.resume_id) if body.resume_id else app.resume_version
    pdf = pdf_file(resume) if resume else None
    if pdf is None:
        warnings.append("No resume PDF attached: upload or compile one on the Resumes page.")
    prof = profile_of(db, user)
    if not (prof.phone and prof.first_name):
        warnings.append("Your profile is missing basics (name/phone): fill it in under Settings → Profile.")
    outputs = db.scalars(select(AIOutput).where(AIOutput.application_id == app.id).order_by(AIOutput.id.desc())).all()
    cover = next((o.output.get("body") for o in outputs if o.kind == "cover_letter"), None)
    answers = [a.model_dump() for a in answers_of(db, user)]
    answers += [
        {"question": o.input.get("question", ""), "answer": o.output.get("answer", "")}
        for o in outputs if o.kind == "screening_answer" and o.input.get("question") and o.output.get("answer")
    ]

    d = _dir(user.id)
    result_path = d / f"{app.id}-result.json"
    result_path.unlink(missing_ok=True)
    payload_path = d / f"{app.id}-{secrets.token_hex(6)}.json"
    payload = {
        "url": app.job_url,
        "profile": prof.model_dump(),
        "answers": answers,
        "resume_pdf": str(pdf) if pdf else None,
        "cover_letter": cover,
        "result_path": str(result_path),
        "profile_dir": str(get_settings().data_path / "autofill-browser"),
        "headless": s.autofill_headless,
        "channel": s.autofill_browser_channel or ("msedge" if sys.platform == "win32" else None),
        "executable_path": os.environ.get("JT_BROWSER_EXECUTABLE") or None,
    }
    payload_path.write_text(json.dumps(payload), encoding="utf-8")
    log = open(d / "autofill.log", "a", encoding="utf-8")  # noqa: SIM115 - handed to the child process, closed below
    kwargs: dict = {"cwd": str(BACKEND_ROOT), "stdout": log, "stderr": log, "stdin": subprocess.DEVNULL}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen([sys.executable, "-m", "app.autofill", str(payload_path)], **kwargs)
    except OSError as e:
        payload_path.unlink(missing_ok=True)
        raise HTTPException(500, f"Couldn't start the browser helper: {e}") from e
    finally:
        log.close()
    log_event(app, "autofill", "Opened the application form in a browser and filled it in")
    db.commit()
    return {
        "started": True,
        "message": "A browser window is opening at the application form. If the site asks you to sign in, do that "
        "there: the form is filled once it shows, and each later step as you reach it. Complete anything outlined "
        "in orange, click Next and Submit yourself, then mark this application as Applied.",
        "warnings": warnings,
    }


@router.get("/applications/{app_id}/autofill")
def autofill_result(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _owned_app(db, user, app_id)
    path = _dir(user.id) / f"{app.id}-result.json"
    if not path.exists():
        return {"status": "none"}
    try:
        return {"status": "done", **json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return {"status": "none"}
