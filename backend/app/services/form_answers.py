"""The AI's answers to what a form still asks, written while its window is open.

Kush, 29 Dec 2026: "i want you to fill the long answers based on what u know about me and my resume". So a question that you answer in your own
words is answered right there in the form, and you read it before you submit. A yes or no, a number, a choice, and a text with something in it that
neither your resume nor your facts say, wait on the application's page for your "Put it in".

The window's process knows neither the AI nor the database. It says what's open (autofill/left_to_you.py) and takes answers as files
(autofill/launch.py). Here every open question is asked of the AI once, as soon as it shows, by a thread that ends with the window."""

import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from .. import ai_models as M
from .. import prompts as P
from ..autofill import drafts, launch
from ..db import must_get
from ..errors import Problem
from ..llm import LLM, MAIN_PROVIDERS, LLMError
from ..models import Application, User
from ..user_settings import profile_of
from .claims import only_true, unbacked

log = logging.getLogger("uvicorn.error")

BATCH, BATCH_SMALL = 12, 5  # questions a request; the smaller is for the free backups, which take less at once
EVERY = 1.5  # seconds between looks at what the form still asks
OPENING = 90.0  # how long the window gets to open


class Open(BaseModel):
    """A question that a form still asks you."""

    id: int
    question: str
    options: list[str] = []
    long: bool = False  # a box for more than a line
    most: int = 0  # characters that it takes; 0 when it doesn't say
    coming: bool = False  # the AI is writing the answer, and it goes in by itself


class Draft(BaseModel):
    """An answer for you to read before it goes in."""

    id: int
    answer: str
    quote: str = ""  # the words on your resume or in your facts that back it; empty when it's that they don't name the company
    unbacked: list[str] = []  # names and numbers in it that neither of them has
    backup: bool = False  # one of the free backups wrote it, not Claude
    doubt: str = ""  # what a second look at it found


@dataclass(frozen=True)
class Applicant:
    """Who applies, for what: all that the AI gets to know, read from the database before it's asked."""

    told: str  # your resume and your facts, as the AI gets them
    stories: str  # what your facts say isn't for an answer: the AI is told not to tell it
    claims: str  # of those, what says that you did or know something
    not_yours: set[str]  # and the skills and tools that you say you don't have
    company: str
    role: str
    jd: str


# ------------------------------------------------------------------ writing
def applicant(db: Session, user: User, app: Application) -> Applicant:
    resume = (app.resume_version.content or "") if app.resume_version else ""
    facts, stories = drafts.for_an_answer(profile_of(db, user).about)
    return Applicant(P.candidate(resume, facts), stories, f"{resume}\n\n{drafts.what_you_claim(facts)}", drafts.what_you_rule_out(facts), app.company, app.role, app.jd_text or "")


def write(llm: LLM, who: Applicant, questions: list[Open]) -> list[Draft]:
    """Answers to what a form still asks, as far as your resume and your facts say them. The rest is left out, and stays yours."""
    here = [q for q in questions if drafts.worked_here(q.question, who.company)]
    out = [Draft(id=q.id, answer=no) for q in here if not drafts.names_them(who.told, who.company) and (no := drafts.the_no_among(q.options) if q.options else "No")]
    for batch in llm.batches([q for q in questions if q not in here], BATCH, BATCH_SMALL):
        asked = {q.id: q for q in batch}
        prompt = P.form_prompt(who.told, who.stories, who.jd, who.company, who.role, [(q.id, q.question, q.options, q.most) for q in batch])
        said = llm.ask(P.BASE_SYSTEM, prompt, M.FormAnswers, "form")
        made = [d for a in said.answers if a.number in asked and (d := _backed(llm, said.by, asked[a.number], a, who))]
        _second_look(llm, who, [(asked[d.id], d) for d in made if goes_in_by_itself(asked[d.id], d)])
        out += made
    return sorted(out, key=lambda d: d.id)


def _second_look(llm: LLM, who: Applicant, unread: list[tuple[Open, Draft]]) -> None:
    """Have what goes in unread read by somebody after all: a request that knows nothing of how it was written. Of 40 answers written on 29 Dec 2026,
    one began "I enjoy-proof aside", which no check on names and numbers finds. Given that one and five others that had gone wrong, among good
    ones, it found all six, three times out of three."""
    if not unread:
        return
    try:
        prompt = P.second_look_prompt(who.told, who.stories, who.jd, who.company, who.role, [(q.id, q.question, d.answer) for q, d in unread])
        looks = {x.number: x for x in llm.ask(P.BASE_SYSTEM, prompt, M.SecondLooks, "check").looks}
    except LLMError as e:
        log.warning("Nobody could take a second look at a form's answers: %s", e)
        looks = {}
    for _, d in unread:
        look = looks.get(d.id)
        d.doubt = "" if look and look.fit else (look.why if look else "") or "nobody has read it a second time."


def _backed(llm: LLM, by: str, q: Open, a: M.FormAnswer, who: Applicant) -> Draft | None:
    """The answer, if it holds: one of the options, and backed by words that are really there. That you don't know something is backed by all that
    you've written, anything else by what you say you did."""
    answer = a.answer.strip()
    if q.options:
        answer = next((o for o in q.options if o.strip().lower() == answer.lower()), "")
    source = who.told if drafts.says_no(answer) else who.claims
    if not answer or not drafts.is_quoted(a.quote, source) or not drafts.backs(a.quote, q.question, answer, q.options):
        return None
    if not q.options:
        answer, cut = only_true(llm, by, answer, who.told, _the_job(who))
        if cut is None:
            return None
    if drafts.leaves_a_gap(answer):
        return None
    return Draft(id=q.id, answer=answer, quote=a.quote.strip(), unbacked=[] if q.options else _not_said(q, answer, who), backup=by not in MAIN_PROVIDERS)


def _the_job(who: Applicant) -> str:
    return f"{who.role} at {who.company}\n{who.jd[:3500]}"


def _not_said(q: Open, answer: str, who: Applicant) -> list[str]:
    """Names and numbers in an answer that neither your resume nor your facts have. The question and the job's description don't back them: they say
    what's wanted, not what you did. A sentence on the job may name what the job is about, though not as something of yours."""
    yours, job = f"{who.claims}\n{who.role} at {who.company}", f"{_the_job(who)}\n{q.question}"
    out: dict[str, str] = {}
    for sentence in drafts.sentences(answer):
        missing, of_you = unbacked(sentence, yours), sentence
        if drafts.is_on_the_job(sentence, who.company):
            of_you = drafts.what_you_did(sentence)
            missing = [n for n in missing if n in unbacked(of_you, yours) or n in unbacked(sentence, yours, job)]
        # `unbacked` looks at neither a sentence's first word nor small letters, so what you rule out is looked for by itself.
        missing += [w for w in re.findall(r"[\w+#.]*[\w+#]", of_you) if w.lower() in who.not_yours]
        out |= {n.lower(): n for n in missing if n.lower() not in out}
    return list(out.values())


def goes_in_by_itself(q: Open, d: Draft) -> bool:
    """A long answer, when Claude wrote it, all that it names is yours, and it fits. The free backups stretch a story now and then: asked for "a recent production
    issue", one had made one of an internship, with a feature that was "erratic" (29 Dec 2026)."""
    return drafts.is_long(q.question, q.options) and not (d.unbacked or d.backup or d.doubt) and (not q.most or len(d.answer) <= q.most)


# ------------------------------------------------------------------ while the window is open
_newest: dict[int, object] = {}  # by application, the last window opened for it: what's written for an older one isn't wanted any more
_writing: set[int] = set()  # the applications whose questions the AI is answering this moment. Not in a file: after a restart nobody is at it


def state(app: Application) -> dict:
    """What the window is doing (launch.result), and whether the AI is at its questions."""
    return launch.result(app) | {"busy": app.id in _writing}


def follow(db: Session, user: User, app: Application, llm: LLM | None) -> None:
    """Answer what this application's window asks, from now until it's closed. Without an AI, all of it stays yours."""
    ident = app.id
    mine = _newest[ident] = object()
    if llm is None:
        return
    now = launch.result(app)
    launch.note(app, trouble="")
    if any(q["id"] not in now["tried"] for q in now.get("open", [])):
        _writing.add(ident)
    own = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    threading.Thread(target=_while_open, args=(own, user.id, ident, llm, lambda: _newest.get(ident) is mine), name=f"form-answers-{ident}", daemon=True).start()


def _while_open(own: sessionmaker, user_id: int, app_id: int, llm: LLM, wanted: Callable[[], bool]) -> None:
    began, asked = time.monotonic(), set[int]()
    while wanted():
        time.sleep(EVERY)
        try:
            state = look(own, user_id, app_id, llm, asked, wanted)
        except Exception:  # the application was deleted meanwhile, say
            log.exception("Couldn't follow the form of application %s", app_id)
            return
        finally:
            _writing.discard(app_id)
        if state == "ended" or (state == "none" and time.monotonic() - began > OPENING):
            return


def look(own: sessionmaker, user_id: int, app_id: int, llm: LLM, asked: set[int], wanted: Callable[[], bool] = lambda: True) -> str:
    """One look at what the form asks: have the AI answer what's new, each question once (`asked`). Returns what the window is doing."""
    with own() as db:  # closed again before the AI is asked
        app = must_get(db, Application, app_id)
        now = launch.result(app)
        fresh = [Open(**q) for q in now.get("open", []) if q["id"] not in asked and q["id"] not in now["tried"]]
        if not fresh or now["state"] in ("none", "ended"):
            return now["state"]
        who = applicant(db, must_get(db, User, user_id), app)
    asked |= {q.id for q in fresh}
    launch.note(app, trouble="")
    _writing.add(app_id)
    try:
        made, trouble = _tried(llm, who, fresh)
    finally:
        _writing.discard(app_id)
    if not wanted():
        return "ended"
    # All of them are kept, also what goes in by itself: a form doesn't always take it, and then the application's page has it.
    launch.note(app, trouble=trouble, tried=[*now["tried"], *([] if trouble else [q.id for q in fresh])], drafts=[*now["drafts"], *(d.model_dump() for d in made.values())])
    for q in fresh:
        d = made.get(q.id)
        if d and goes_in_by_itself(q, d):
            launch.send(app, q.id, q.question, d.answer, d.quote, by_itself=True)
        elif d or q.coming:  # it's yours, and there may be an answer waiting for you on the application's page
            launch.send(app, q.id, q.question, waits=d is not None)
    return now["state"]


def _tried(llm: LLM, who: Applicant, questions: list[Open]) -> tuple[dict[int, Draft], str]:
    if not who.claims.strip():
        return {}, "Your resume version has no text yet. Paste it on the Resumes page, so that the AI has something to answer from."
    try:
        return {d.id: d for d in write(llm, who, questions)}, ""
    except (LLMError, Problem) as e:
        log.warning("The AI couldn't answer a form's questions: %s", e)
        return {}, str(e)
    except Exception:
        log.exception("Something unexpected happened while the AI answered a form's questions")
        return {}, "something unexpected happened (the details are in the server log)."
