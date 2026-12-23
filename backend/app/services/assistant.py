"""What you ask the AI for yourself: a resume review, a tailored resume, a cover letter, an answer to a screening
question, a prep sheet. What it writes for an application is kept with it."""

from collections import Counter

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..errors import Invalid
from ..llm import LLM
from ..models import AIOutput, Application, ResumeVersion, Round, User
from ..pipeline import log_event
from ..schemas import AnswerRequest, CoverLetterRequest
from ..user_settings import profile_of
from .claims import unbacked


def _usable(resume: ResumeVersion | None) -> ResumeVersion:
    if resume is None:
        raise Invalid("Pick a resume version to use.")
    if not (resume.content or "").strip():
        raise Invalid(f"Resume version '{resume.name}' has no content yet. Paste its text or LaTeX on the Resumes page.")
    return resume


def _candidate(db: Session, user: User, resume: ResumeVersion) -> str:
    """What the AI may say about you: what's on the resume, and your facts from Settings → Facts for the AI."""
    return P.candidate(resume.content or "", profile_of(db, user).about)


def _keep(db: Session, app: Application, kind: str, asked: dict, answer: BaseModel, **more: object) -> AIOutput:
    row = AIOutput(application_id=app.id, kind=kind, input=asked, output=answer.model_dump() | more)
    db.add(row)
    log_event(app, "ai", f"AI: {kind.replace('_', ' ')} generated")
    db.commit()
    db.refresh(row)
    return row


def review(db: Session, user: User, llm: LLM, resume: ResumeVersion, role_type: str | None, jd_text: str | None) -> None:
    prompt = P.review_prompt(_candidate(db, user, _usable(resume)), role_type, jd_text)
    resume.review = llm.ask(P.BASE_SYSTEM, prompt, M.ReviewOut, "review").model_dump()
    db.commit()
    db.refresh(resume)


def tailor(db: Session, user: User, llm: LLM, app: Application, base: ResumeVersion, use_it: bool) -> tuple[ResumeVersion, AIOutput]:
    """A new resume version written for this application's job description, and what in it you never said."""
    if not (app.jd_text or "").strip():
        raise Invalid("Paste the job description into this application first.")
    who = _candidate(db, user, _usable(base))
    answer = llm.ask(P.BASE_SYSTEM, P.tailor_prompt(who, app.jd_text or "", app.company, app.role), M.TailorOut, "tailor")
    root = base.parent or base  # tailor-of-a-tailor still groups under the original base version
    tailored = ResumeVersion(
        user_id=app.user_id,
        name=f"{root.name} → {app.company}"[:120],
        description=f"Tailored for {app.role} at {app.company}",
        content=answer.tailored_resume,
        parent_id=root.id,
        application_id=app.id,
    )
    db.add(tailored)
    db.flush()
    if use_it:
        app.resume_version_id = tailored.id
    row = _keep(db, app, "tailor", {"resume_id": base.id, "tailored_resume_id": tailored.id}, answer,
                unbacked=unbacked(answer.tailored_resume, who))
    db.refresh(tailored)
    return tailored, row


def cover_letter(db: Session, user: User, llm: LLM, app: Application, resume: ResumeVersion | None,
                 wish: CoverLetterRequest) -> AIOutput:
    resume = _usable(resume)
    prompt = P.cover_prompt(_candidate(db, user, resume), app.jd_text, app.company, app.role, wish.tone, wish.max_words, user.name)
    answer = llm.ask(P.BASE_SYSTEM, prompt, M.CoverOut, "cover")
    return _keep(db, app, "cover_letter", wish.model_dump() | {"resume_id": resume.id}, answer)


def answer_question(db: Session, user: User, llm: LLM, app: Application, resume: ResumeVersion | None,
                    wish: AnswerRequest) -> AIOutput:
    resume = _usable(resume)
    prompt = P.answer_prompt(_candidate(db, user, resume), app.jd_text, app.company, app.role, wish.question, wish.max_words)
    answer = llm.ask(P.BASE_SYSTEM, prompt, M.AnswerOut, "answer")
    return _keep(db, app, "screening_answer", wish.model_dump() | {"resume_id": resume.id}, answer)


def prep_sheet(db: Session, user: User, llm: LLM, app: Application, resume: ResumeVersion | None) -> AIOutput:
    resume = _usable(resume)
    weak = weak_topics(db, app.user_id)
    asked_before = "\n".join(f"- [{r.round_type.value}] {r.questions}" for r in app.rounds if r.questions)
    who = _candidate(db, user, resume)
    prompt = P.prep_prompt(who, app.jd_text, app.company, app.role, app.role_type.value, weak, asked_before)
    answer = llm.ask(P.BASE_SYSTEM, prompt, M.PrepOut, "prep")
    return _keep(db, app, "prep", {"resume_id": resume.id, "weak_topics": weak}, answer)


def weak_topics(db: Session, user_id: int) -> list[str]:
    """The 20 topics that tripped you up most, across all your applications."""
    met: Counter[str] = Counter()
    for topics in db.scalars(select(Round.struggled_topics).join(Application).where(Application.user_id == user_id)):
        met.update(topics or [])
    return [t for t, _ in met.most_common(20)]
