"""AI features: resume review, tailoring, cover letters, screening answers, interview prep.

Endpoints are plain `def` so FastAPI runs them in a worker thread; the LLM call can take a minute.
"""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..config import get_settings
from ..db import get_db
from ..llm import LLM, USAGE, LLMChain, LLMError, get_llm
from ..models import AIOutput, Application, ApplicationEvent, ResumeVersion, Round, User
from ..owner import is_owner
from ..ratelimit import limiter
from ..schemas import (
    AIOutputOut,
    AIStatus,
    AnswerRequest,
    CoverLetterRequest,
    PrepRequest,
    ResumeOut,
    ReviewRequest,
    TailorRequest,
    TailorResult,
)
from ..security import get_current_user
from .applications import _owned_app
from .resumes import get_owned_resume

router = APIRouter(prefix="/api", tags=["ai"])


OWNER_ONLY = (
    "AI here runs on the app owner's Claude Code login, which is for their personal use only. To enable AI for other "
    "accounts, the owner can add a free backup (GROQ_API_KEY and others in backend/.env) or set "
    "LLM_PROVIDER=anthropic_api."
)


def ai_for(db: Session, user: User, llm: LLM) -> LLM | None:
    """The AI this account's data may go to. Anthropic doesn't allow routing other people's requests through a
    Free/Pro/Max login, so only the owner gets Claude Code; others get the free backups or the Anthropic API."""
    owner = is_owner(db, user)
    if isinstance(llm, LLMChain):
        return llm.for_owner(owner)
    return llm if owner or llm.name != "claude_code" else None


def use_ai(db: Session, user: User, llm: LLM) -> LLM | None:
    """For background work (email sync, discovery): the AI for this account's data, or None to go without."""
    mine = ai_for(db, user, llm)
    return mine if mine is not None and mine.status()[0] else None


def ai_allowed(db: Session, user: User, llm: LLM) -> bool:
    return use_ai(db, user, llm) is not None


def require_ai_access(
    db: Session = Depends(get_db), user: User = Depends(get_current_user), llm: LLM = Depends(get_llm)
) -> LLM:
    mine = ai_for(db, user, llm)
    if mine is None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, OWNER_ONLY)
    limiter.check(f"ai:{user.id}", get_settings().ai_requests_per_hour, 3600)
    return mine


def call_llm(llm: LLM, system: str, prompt: str, schema: dict, model: type[BaseModel]) -> dict:
    # With backups, an answer that doesn't fit the model goes to the next provider instead of failing the request.
    check = {"check": model.model_validate} if isinstance(llm, LLMChain) else {}
    try:
        raw = llm.complete_json(system, prompt, schema, task=model.__name__.removesuffix("Out").lower(), **check)
    except LLMError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(e))
    try:
        return model.model_validate(raw).model_dump()
    except ValidationError as e:
        where = ", ".join(".".join(str(p) for p in err["loc"]) for err in e.errors()[:3])
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, f"The AI returned an incomplete response ({where}). Please try again."
        )


def _resume_text(db: Session, user: User, app: Application | None, resume_id: int | None) -> ResumeVersion:
    if resume_id is not None:
        r = get_owned_resume(db, user, resume_id)
    elif app is not None and app.resume_version is not None:
        r = app.resume_version
    else:
        raise HTTPException(422, "Pick a resume version to use.")
    if not (r.content or "").strip():
        raise HTTPException(
            422,
            f"Resume version '{r.name}' has no content yet. Paste its text or LaTeX on the Resumes page.",
        )
    return r


def _save(db: Session, app: Application, kind: str, inp: dict, out: dict) -> AIOutput:
    row = AIOutput(application_id=app.id, kind=kind, input=inp, output=out)
    db.add(row)
    db.add(ApplicationEvent(application_id=app.id, kind="ai", detail=f"AI: {kind.replace('_', ' ')} generated"))
    db.commit()
    db.refresh(row)
    return row


def usage_today() -> str:
    """A one-line summary of today's AI use since the app started (the server log has every request)."""
    day = USAGE.get(date.today().isoformat()) or {}
    calls = sum(int(t["calls"]) for t in day.values())
    if not calls:
        return ""
    tokens = sum(int(t["in"]) + int(t["out"]) for t in day.values())
    parts = ", ".join(f"{task} {int(t['calls'])}" for task, t in sorted(day.items(), key=lambda kv: -kv[1]["calls"]))
    return f"Today: {calls} AI request{'' if calls == 1 else 's'}, about {max(1, round(tokens / 1000))}k tokens ({parts})."


@router.get("/ai/status", response_model=AIStatus)
def ai_status(llm: LLM = Depends(get_llm), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    mine = ai_for(db, user, llm)
    if mine is None:
        return AIStatus(provider=llm.name, available=False, detail=OWNER_ONLY)
    ok, detail = mine.status()
    return AIStatus(provider=mine.name, available=ok, detail=detail, usage=usage_today())


@router.post("/resumes/{resume_id}/review", response_model=ResumeOut)
def review_resume(
    resume_id: int,
    body: ReviewRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    r = _resume_text(db, user, None, resume_id)
    target = body.target_role_type.value if body.target_role_type else None
    out = call_llm(llm, P.BASE_SYSTEM, P.review_prompt(r.content, target, body.jd_text), P.REVIEW_SCHEMA, M.ReviewOut)
    r.review = out
    db.commit()
    db.refresh(r)
    return r


@router.post("/applications/{app_id}/tailor", response_model=TailorResult)
def tailor_resume(
    app_id: int,
    body: TailorRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = _owned_app(db, user, app_id)
    if not (app.jd_text or "").strip():
        raise HTTPException(422, "Paste the job description into this application first.")
    base = _resume_text(db, user, app, body.resume_id)
    out = call_llm(llm, P.BASE_SYSTEM, P.tailor_prompt(base.content, app.jd_text, app.company, app.role), P.TAILOR_SCHEMA, M.TailorOut)

    root = base.parent or base  # tailor-of-a-tailor still groups under the original base version
    tailored = ResumeVersion(
        user_id=user.id,
        name=f"{root.name} → {app.company}"[:120],
        description=f"Tailored for {app.role} at {app.company}",
        content=out["tailored_resume"],
        parent_id=root.id,
        application_id=app.id,
    )
    db.add(tailored)
    db.flush()
    if body.use_for_application:
        app.resume_version_id = tailored.id
    row = _save(db, app, "tailor", {"resume_id": base.id, "tailored_resume_id": tailored.id}, out)
    db.refresh(tailored)
    return TailorResult(resume=ResumeOut.model_validate(tailored), output=AIOutputOut.model_validate(row))


@router.post("/applications/{app_id}/cover-letter", response_model=AIOutputOut)
def cover_letter(
    app_id: int,
    body: CoverLetterRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = _owned_app(db, user, app_id)
    r = _resume_text(db, user, app, body.resume_id)
    prompt = P.cover_prompt(r.content, app.jd_text, app.company, app.role, body.tone, body.max_words, user.name)
    out = call_llm(llm, P.BASE_SYSTEM, prompt, P.COVER_SCHEMA, M.CoverOut)
    return _save(db, app, "cover_letter", body.model_dump() | {"resume_id": r.id}, out)


@router.post("/applications/{app_id}/answer", response_model=AIOutputOut)
def screening_answer(
    app_id: int,
    body: AnswerRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = _owned_app(db, user, app_id)
    r = _resume_text(db, user, app, body.resume_id)
    prompt = P.answer_prompt(r.content, app.jd_text, app.company, app.role, body.question, body.max_words)
    out = call_llm(llm, P.BASE_SYSTEM, prompt, P.ANSWER_SCHEMA, M.AnswerOut)
    return _save(db, app, "screening_answer", body.model_dump() | {"resume_id": r.id}, out)


@router.post("/applications/{app_id}/prep", response_model=AIOutputOut)
def interview_prep(
    app_id: int,
    body: PrepRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = _owned_app(db, user, app_id)
    r = _resume_text(db, user, app, body.resume_id)
    # Past weak spots across *all* the user's applications feed the prep sheet.
    weak: dict[str, int] = {}
    for topics in db.scalars(
        select(Round.struggled_topics).join(Application).where(Application.user_id == user.id)
    ):
        for t in topics or []:
            weak[t] = weak.get(t, 0) + 1
    weak_sorted = [t for t, _ in sorted(weak.items(), key=lambda kv: -kv[1])][:20]
    past_q = "\n".join(f"- [{x.round_type.value}] {x.questions}" for x in app.rounds if x.questions)
    prompt = P.prep_prompt(r.content, app.jd_text, app.company, app.role, app.role_type.value, weak_sorted, past_q)
    out = call_llm(llm, P.BASE_SYSTEM, prompt, P.PREP_SCHEMA, M.PrepOut)
    return _save(db, app, "prep", {"resume_id": r.id, "weak_topics": weak_sorted}, out)


@router.get("/applications/{app_id}/ai-outputs", response_model=list[AIOutputOut])
def list_outputs(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = _owned_app(db, user, app_id)
    return db.scalars(
        select(AIOutput).where(AIOutput.application_id == app.id).order_by(AIOutput.id.desc())
    ).all()


@router.delete("/ai-outputs/{output_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_output(output_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.get(AIOutput, output_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    _owned_app(db, user, row.application_id)
    db.delete(row)
    db.commit()
