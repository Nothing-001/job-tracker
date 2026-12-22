"""AI features: resume review, tailoring, cover letters, screening answers, interview prep.

Endpoints are plain `def` so FastAPI runs them in a worker thread; the LLM call can take a minute.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..access import owned, require_ai_access
from ..db import get_db
from ..llm import LLM, ask, get_llm, usage_today
from ..models import AIOutput, Application, ApplicationEvent, ResumeVersion, Round, User
from ..owner import NO_AI_FOR_ACCOUNT, ai_for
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

router = APIRouter(prefix="/api", tags=["ai"])


def _resume_text(db: Session, user: User, app: Application | None, resume_id: int | None) -> ResumeVersion:
    if resume_id is not None:
        r = owned(db, user, ResumeVersion, resume_id)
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


@router.get("/ai/status", response_model=AIStatus)
def ai_status(llm: LLM = Depends(get_llm), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    mine = ai_for(db, user, llm)
    if mine is None:
        return AIStatus(provider=llm.name, available=False, detail=NO_AI_FOR_ACCOUNT)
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
    out = ask(llm, P.BASE_SYSTEM, P.review_prompt(r.content or "", target, body.jd_text), P.REVIEW_SCHEMA, M.ReviewOut)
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
    app = owned(db, user, Application, app_id)
    if not (app.jd_text or "").strip():
        raise HTTPException(422, "Paste the job description into this application first.")
    base = _resume_text(db, user, app, body.resume_id)
    out = ask(llm, P.BASE_SYSTEM, P.tailor_prompt(base.content or "", app.jd_text or "", app.company, app.role), P.TAILOR_SCHEMA, M.TailorOut)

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
    app = owned(db, user, Application, app_id)
    r = _resume_text(db, user, app, body.resume_id)
    prompt = P.cover_prompt(r.content or "", app.jd_text, app.company, app.role, body.tone, body.max_words, user.name)
    out = ask(llm, P.BASE_SYSTEM, prompt, P.COVER_SCHEMA, M.CoverOut)
    return _save(db, app, "cover_letter", body.model_dump() | {"resume_id": r.id}, out)


@router.post("/applications/{app_id}/answer", response_model=AIOutputOut)
def screening_answer(
    app_id: int,
    body: AnswerRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = owned(db, user, Application, app_id)
    r = _resume_text(db, user, app, body.resume_id)
    prompt = P.answer_prompt(r.content or "", app.jd_text, app.company, app.role, body.question, body.max_words)
    out = ask(llm, P.BASE_SYSTEM, prompt, P.ANSWER_SCHEMA, M.AnswerOut)
    return _save(db, app, "screening_answer", body.model_dump() | {"resume_id": r.id}, out)


@router.post("/applications/{app_id}/prep", response_model=AIOutputOut)
def interview_prep(
    app_id: int,
    body: PrepRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = owned(db, user, Application, app_id)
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
    prompt = P.prep_prompt(r.content or "", app.jd_text, app.company, app.role, app.role_type.value, weak_sorted, past_q)
    out = ask(llm, P.BASE_SYSTEM, prompt, P.PREP_SCHEMA, M.PrepOut)
    return _save(db, app, "prep", {"resume_id": r.id, "weak_topics": weak_sorted}, out)


@router.get("/applications/{app_id}/ai-outputs", response_model=list[AIOutputOut])
def list_outputs(app_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    app = owned(db, user, Application, app_id)
    return db.scalars(
        select(AIOutput).where(AIOutput.application_id == app.id).order_by(AIOutput.id.desc())
    ).all()


@router.delete("/ai-outputs/{output_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_output(output_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(owned(db, user, AIOutput, output_id))
    db.commit()
