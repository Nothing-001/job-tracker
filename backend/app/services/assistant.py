"""What you ask the AI for yourself: a resume review, a tailored resume, a cover letter, an answer to a screening
question, a prep sheet. What it writes for an application is kept with it."""

from collections import Counter

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..errors import Invalid
from ..llm import LLM, MAIN_PROVIDERS, LLMError
from ..models import AIOutput, Application, ResumeVersion, Round, User
from ..pipeline import log_event
from ..schemas import AnswerRequest, CoverLetterRequest
from ..user_settings import preferences_of, profile_of
from .claims import only_true, unbacked
from .matching import resume_fit


def _usable(resume: ResumeVersion | None) -> ResumeVersion:
    if resume is None:
        raise Invalid("Pick a resume version to use.")
    if not (resume.content or "").strip():
        raise Invalid(f"Resume version '{resume.name}' has no content yet. Paste its text or LaTeX on the Resumes page.")
    return resume


def _candidate(db: Session, user: User, resume: ResumeVersion) -> str:
    """What the AI may say about you: what's on the resume, and your facts from Settings → Facts for the AI."""
    return P.candidate(resume.content or "", profile_of(db, user).about)


def _about(app: Application) -> str:
    """What a letter may say about the job without its being about you."""
    return f"{app.role} at {app.company}\n{(app.jd_text or '')[:3500]}"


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


def _second_look(db: Session, user: User, llm: LLM, app: Application, base: ResumeVersion, answer: M.TailorOut, who: str) -> list[str] | None:
    """What a free backup's tailoring still needs: claims you never made taken out, and both versions scored by the model that
    judges jobs, since the one that writes best scores worst. Returns what was taken out (None: nobody could check it)."""
    written = answer.tailored_resume
    answer.tailored_resume, cut = only_true(llm, answer.by, written, who)
    lost = [k for k in answer.matched_keywords if k.lower() in written.lower() and k.lower() not in answer.tailored_resume.lower()]
    answer.matched_keywords = [k for k in answer.matched_keywords if k not in lost]
    answer.missing_keywords += lost
    try:
        prefs = preferences_of(db, user)
        before, after = (resume_fit(llm, text or "", prefs, app) for text in (base.content, answer.tailored_resume))
    except LLMError:
        return cut  # its own scores stay
    if before is not None and after is not None:
        answer.match_score_before, answer.match_score_after = before, after
    return cut


def tailor(db: Session, user: User, llm: LLM, app: Application, base: ResumeVersion, use_it: bool) -> tuple[ResumeVersion, AIOutput]:
    """A new resume version written for this application's job description, and what in it you never said."""
    if not (app.jd_text or "").strip():
        raise Invalid("Paste the job description into this application first.")
    who = _candidate(db, user, _usable(base))
    answer = llm.ask(P.BASE_SYSTEM, P.tailor_prompt(who, app.jd_text or "", app.company, app.role), M.TailorOut, "tailor")
    cut = [] if answer.by in MAIN_PROVIDERS else _second_look(db, user, llm, app, base, answer, who)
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
                unbacked=unbacked(answer.tailored_resume, who), cut=cut)
    db.refresh(tailored)
    return tailored, row


def cover_letter(db: Session, user: User, llm: LLM, app: Application, resume: ResumeVersion | None,
                 wish: CoverLetterRequest) -> AIOutput:
    resume = _usable(resume)
    who = _candidate(db, user, resume)
    prompt = P.cover_prompt(who, app.jd_text, app.company, app.role, wish.tone, wish.max_words, user.name)
    answer = llm.ask(P.BASE_SYSTEM, prompt, M.CoverOut, "cover")
    answer.body, cut = only_true(llm, answer.by, answer.body, who, _about(app))
    return _keep(db, app, "cover_letter", wish.model_dump() | {"resume_id": resume.id}, answer, cut=cut)


def answer_question(db: Session, user: User, llm: LLM, app: Application, resume: ResumeVersion | None,
                    wish: AnswerRequest) -> AIOutput:
    resume = _usable(resume)
    who = _candidate(db, user, resume)
    prompt = P.answer_prompt(who, app.jd_text, app.company, app.role, wish.question, wish.max_words)
    answer = llm.ask(P.BASE_SYSTEM, prompt, M.AnswerOut, "answer")
    answer.answer, cut = only_true(llm, answer.by, answer.answer, who, _about(app))
    return _keep(db, app, "screening_answer", wish.model_dump() | {"resume_id": resume.id}, answer, cut=cut)


def prep_sheet(db: Session, user: User, llm: LLM, app: Application, resume: ResumeVersion | None) -> AIOutput:
    resume = _usable(resume)
    weak = weak_topics(db, app.user_id)
    asked_before = "\n".join(f"- [{r.round_type.value}] {r.questions}" for r in app.rounds if r.questions)
    who = _candidate(db, user, resume)
    prompt = P.prep_prompt(who, app.jd_text, app.company, app.role, app.role_type.value, weak, asked_before)
    answer = llm.ask(P.BASE_SYSTEM, prompt, M.PrepOut, "prep")
    answer.pitch, cut = only_true(llm, answer.by, answer.pitch, who, _about(app))
    return _keep(db, app, "prep", {"resume_id": resume.id, "weak_topics": weak}, answer, cut=cut)


def weak_topics(db: Session, user_id: int) -> list[str]:
    """The 20 topics that tripped you up most, across all your applications."""
    met: Counter[str] = Counter()
    for topics in db.scalars(select(Round.struggled_topics).join(Application).where(Application.user_id == user_id)):
        met.update(topics or [])
    return [t for t, _ in met.most_common(20)]
