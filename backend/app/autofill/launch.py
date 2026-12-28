"""Open the form-filling browser for an application, in a process of its own (python -m app.autofill), and read back
how it's going. The hand-over is a file: what to fill in goes one way, the result comes back the other, written anew each
time something changes. Answers to what the form still asks go to the window the same way, a file for each."""

import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import browser
from ..blocked_sites import blocked_host, hands_off
from ..config import get_settings
from ..errors import Invalid, Problem
from ..job_pages import anybodys_form, host_of, only_lists, takes_applications
from ..models import AIOutput, Application, JobPosting, ResumeVersion, User
from ..pipeline import log_event
from ..services import files
from ..services.filters import by_a_listing
from ..services.sources import is_indian
from ..user_settings import Profile, answers_of, profile_of
from . import drafts, handover

BACKEND_ROOT = Path(__file__).resolve().parents[2]
SILENT = 180.0  # seconds without a sign of life from the browser's process, which gives one every few seconds, or after a slow page
# Whether the AI is at it, the questions it has been asked, what waits for you to approve it, and why it couldn't answer.
NOTHING_WRITTEN: dict = {"busy": False, "tried": [], "drafts": [], "trouble": ""}


def _result_file(app: Application) -> Path:
    return files.folder(app.user_id, "autofill") / f"{app.id}-result.json"


def _answer_files(app: Application) -> Path:
    """What the names of the files with answers begin with: 12-answer-3.json is for the form's third question."""
    return files.folder(app.user_id, "autofill") / f"{app.id}-answer-"


def _notes_file(app: Application) -> Path:
    """How the AI is doing with the form's questions (`note`)."""
    return files.folder(app.user_id, "autofill") / f"{app.id}-notes.json"


def _yes_file(app: Application) -> Path:
    """You've looked at a form that the browser asked about, and it's the company's."""
    return files.folder(app.user_id, "autofill") / f"{app.id}-yes"


def _what_opens(db: Session, app: Application) -> str | None:
    """The application's link, or the job on the company's own site, when the link leads to a page that only lists it and a check has
    found that since. A link you've put there yourself is the one to open."""
    if takes_applications(app.job_url, app.company):
        return app.job_url
    return db.scalar(select(JobPosting.twin_url).where(
        JobPosting.application_id == app.id, JobPosting.url == app.job_url, JobPosting.twin_url.is_not(None)).limit(1)) or app.job_url


def _by_a_listing(db: Session, app: Application, url: str | None) -> bool:
    """Whether the job this application was made from has the address from a listing (filters.by_a_listing). You put it there otherwise."""
    p = db.scalar(select(JobPosting).where(JobPosting.application_id == app.id).limit(1))
    return p is not None and by_a_listing(p, url)


def unproven_form(db: Session, app: Application) -> bool:
    """Whether an application's link opens a form that anybody can make, and nothing but a listing says that it's the company's."""
    url = _what_opens(db, app)
    return anybodys_form(url) and _by_a_listing(db, app, url)


def _to_attach(db: Session, user: User, chosen: ResumeVersion | None) -> tuple[ResumeVersion | None, Path | None]:
    """The version that goes along, and its PDF: the one chosen for this application, or else your newest one. Those tailored for a job
    are for that job only."""
    yours = select(ResumeVersion).where(ResumeVersion.user_id == user.id, ResumeVersion.parent_id.is_(None), ResumeVersion.application_id.is_(None))
    versions = [chosen] if chosen else db.scalars(yours.order_by(ResumeVersion.id.desc()))
    return next(((r, pdf) for r in versions if (pdf := files.pdf_to_send(r))), (chosen, None))


def start(db: Session, user: User, app: Application, resume: ResumeVersion | None, writes: bool = False) -> tuple[str, list[str]]:
    """Open the job in a browser window that finds the way to its form and fills it in. Returns what to expect, and what's
    missing, so you know what you'll have to add yourself. `writes`: the AI answers what's left (services/form_answers.py)."""
    if not app.job_url:
        raise Invalid("Add the job posting link to this application first (Edit → Job URL).")
    url = _what_opens(db, app) or app.job_url
    if blocked_host(host_of(url)):
        raise Invalid(
            "LinkedIn, Naukri, Indeed and Glassdoor don't allow automated form filling, and accounts that use it can "
            "get restricted. Open the job there yourself. If its Apply button leads to the company's own site, put that link "
            "here (Edit → Job URL), and that form can be filled.")
    if not browser.installed():
        raise Invalid("Playwright isn't installed: run  .venv\\Scripts\\python -m pip install playwright")
    resume, pdf = _to_attach(db, user, resume)
    if pdf and app.resume_version_id is None:
        app.resume_version = resume  # a job added from Discover has none: the application says which one went along
    profile = profile_of(db, user)
    for old in (_result_file(app), _yes_file(app), _notes_file(app), *_answer_files(app).parent.glob(f"{_answer_files(app).name}*")):
        old.unlink(missing_ok=True)
    payload = _hand_over(db, user, app, url, profile, resume, pdf) | {"writes": writes}
    _open_browser(app, payload)
    log_event(app, "autofill", f"Opened {host_of(url)} in a browser window to fill in the application form")
    db.commit()
    with_it = f" It attaches {resume.name}." if resume and pdf and not (payload["tailored"] and payload["ai_rule"]) else ""
    return _what_to_expect(url, app.company, unproven_form(db, app)) + with_it, _missing(profile, pdf)


def _what_to_expect(url: str, company: str, unproven: bool) -> str:
    host = host_of(url)
    if unproven:
        return (f"A browser window is opening with the job's form. Anybody can make such a form, so look whether it's {company}'s. "
                "Job Tracker fills it in once you've said so here.")
    if hands_off(host):
        return (f"A browser window is opening at {host}. Its terms don't allow automated tools, so press Apply there yourself: "
                f"the form is filled in once you're on {company}'s own site.")
    if not takes_applications(url, company):
        return f"A browser window is opening. {host} only lists this job, so Job Tracker goes on from there to {company}'s own page."
    return "A browser window is opening. Job Tracker goes from the job's page to the application form there, and fills it in."


def _missing(profile: Profile, pdf: Path | None) -> list[str]:
    out = []
    if pdf is None:
        out.append("There's no resume to attach. Add a version with text or a PDF on the Resumes page.")
    if not (profile.phone and profile.first_name):
        out.append("Your profile is missing basics (name/phone): fill it in under Settings → Your details.")
    return out


def _hand_over(db: Session, user: User, app: Application, url: str, profile: Profile, resume: ResumeVersion | None, pdf: Path | None) -> dict:
    """Everything the browser needs: your profile, your saved answers and what the AI wrote for this application, marked as that: some
    employers don't want it (drafts.rule_on_ai)."""
    s = get_settings()
    written = db.scalars(select(AIOutput).where(AIOutput.application_id == app.id).order_by(AIOutput.id.desc())).all()
    answers = [a.model_dump() for a in answers_of(db, user)]
    answers += [
        {"question": o.input.get("question", ""), "answer": o.output.get("answer", ""), "by_ai": True, "only_there": bool(o.input.get("approved"))}
        for o in written if o.kind == "screening_answer" and o.input.get("question") and o.output.get("answer")
    ]
    return {
        "url": url,
        "company": app.company,  # whose site is trusted with your details, and
        "role": app.role,  # which of the jobs on a page is this one
        "at_home": is_indian(app.location),  # your details say that you may work in India, not elsewhere
        "yours": not _by_a_listing(db, app, url) and not only_lists(url),  # so whose page the link opens is known
        "profile": profile.model_dump(exclude={"about"}),  # that part is only for the AI
        "answers": answers,
        "resume_pdf": str(pdf) if pdf else None,
        "tailored": bool(resume and (resume.parent_id or resume.application_id)),  # the AI wrote this version for a job
        "ai_rule": drafts.rule_on_ai(app.jd_text or ""),
        "cover_letter": next((o.output.get("body") for o in written if o.kind == "cover_letter"), None),
        "result_path": str(_result_file(app)),
        "yes_path": str(_yes_file(app)),
        "answer_files": str(_answer_files(app)),
        "profile_dir": str(s.data_path / "autofill-browser"),
        "headless": s.autofill_headless,
        "channel": browser.channel(),
        "executable_path": browser.executable(),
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
    """What the browser is doing, what it filled in and what it left for you: from when it opens until you close the window
    ("ended"). "none" before that. With it, how the AI is doing with the rest."""
    notes, now = NOTHING_WRITTEN | (handover.read(_notes_file(app)) or {}), handover.read(_result_file(app))
    if now is None:
        return {"state": "none"} | notes
    now |= notes
    silent = time.time() - _result_file(app).stat().st_mtime
    if silent > SILENT:  # the laptop was shut down with the window open, say
        now["state"] = "ended"
    if _is_asking(now) and _yes_file(app).exists():  # you've answered, and it goes on at its next look
        now.update(state="looking", note="", asks=False)
    return now


def note(app: Application, **news: object) -> None:
    """Keep how the AI is doing with the form's questions, for the application's page."""
    handover.write(_notes_file(app), (handover.read(_notes_file(app)) or {}) | news)


def send(app: Application, number: int, question: str, answer: str = "", quote: str = "", by_itself: bool = False, waits: bool = False) -> None:
    """An answer for the window, to one of its questions. It goes with the question's own words, so that one that's late can't land in another
    form's. `by_itself`: the AI wrote it and you haven't read it yet, which the window tells you. Without an answer it says that the question is
    yours, and whether something for it `waits` for you on the application's page."""
    said = {"question": question, "answer": answer, "quote": quote, "by_itself": by_itself, "waits": waits}
    handover.write(_answer_files(app).with_name(f"{_answer_files(app).name}{number}.json"), said)


def is_open(app: Application) -> bool:
    """Whether the window for this application is open right now."""
    return result(app)["state"] not in ("none", "ended")


def approve(db: Session, app: Application, number: int, answer: str) -> dict:
    """You've read an answer to a question that the form still asks, and it may go in. It's kept with the application as well, so that
    it's there when you fill in the form again."""
    now = result(app)
    asked = next((q for q in now.get("open", []) if q["id"] == number), None)
    if asked is None:
        raise Invalid("The form doesn't ask this any more.")
    answer = answer.strip()
    if asked["options"] and answer not in asked["options"]:
        raise Invalid("Choose one of the form's own options.")
    if not answer or drafts.leaves_a_gap(answer):
        raise Invalid("Finish the answer first: it still has a gap in [brackets].")
    if asked["most"] and len(answer) > asked["most"]:
        raise Invalid(f"The form takes at most {asked['most']} characters here, and this has {len(answer)}.")
    db.add(AIOutput(application_id=app.id, kind="screening_answer", input={"question": asked["question"], "resume_id": app.resume_version_id, "approved": True},
                    output={"answer": answer, "notes": ""}))
    db.commit()
    if now["state"] != "ended":
        send(app, number, asked["question"], answer)
    return result(app)


def _is_asking(now: dict) -> bool:
    return now["state"] == "waiting" and bool(now.get("asks"))


def go_on(app: Application) -> dict:
    """You've looked at the form that the browser asks about, and it's the company's: it may be filled in."""
    if not _is_asking(result(app)):
        raise Invalid("The browser window isn't asking about a form right now.")
    _yes_file(app).touch()
    return result(app)
