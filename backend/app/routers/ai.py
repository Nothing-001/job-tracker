"""AI features: resume review, tailoring, cover letters, screening answers, interview prep.

Endpoints are plain `def` so FastAPI runs them in a worker thread; the LLM call can take a minute.
"""

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import owned, require_ai_access
from ..db import get_db
from ..llm import LLM, get_llm, usage_today
from ..models import AIOutput, Application, ResumeVersion, User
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
from ..services import assistant

router = APIRouter(prefix="/api", tags=["ai"])


def _resume(db: Session, user: User, app: Application, resume_id: int | None) -> ResumeVersion | None:
    """The version you picked, else the one this application uses."""
    return owned(db, user, ResumeVersion, resume_id) if resume_id is not None else app.resume_version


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
    r = owned(db, user, ResumeVersion, resume_id)
    assistant.review(db, llm, r, body.target_role_type.value if body.target_role_type else None, body.jd_text)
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
    base = owned(db, user, ResumeVersion, body.resume_id)
    tailored, row = assistant.tailor(db, llm, app, base, body.use_for_application)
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
    return assistant.cover_letter(db, user, llm, app, _resume(db, user, app, body.resume_id), body)


@router.post("/applications/{app_id}/answer", response_model=AIOutputOut)
def screening_answer(
    app_id: int,
    body: AnswerRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = owned(db, user, Application, app_id)
    return assistant.answer_question(db, llm, app, _resume(db, user, app, body.resume_id), body)


@router.post("/applications/{app_id}/prep", response_model=AIOutputOut)
def interview_prep(
    app_id: int,
    body: PrepRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    llm: LLM = Depends(require_ai_access),
):
    app = owned(db, user, Application, app_id)
    return assistant.prep_sheet(db, llm, app, _resume(db, user, app, body.resume_id))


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
