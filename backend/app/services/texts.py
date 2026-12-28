"""Jobs stored without their description. Many sites list jobs without describing them, and each description is a request
of its own, so a check reads only so many (fetching.read_descriptions). The others get theirs from the checks that follow
(`fill`), or as soon as you open one (`read_now`)."""

import logging
from contextlib import suppress

import httpx
from sqlalchemy.orm import Session

from ..errors import Invalid, NoAnswer, Problem
from ..llm import LLM
from ..models import JobPosting, User
from ..user_settings import preferences_of
from . import sources as S
from .closing import site_name, where_to_ask
from .matching import ai_rerank_one, forget_review
from .postings import fill_in, score
from .sources import DiscoveryError, RawPosting

log = logging.getLogger("uvicorn.error")

Missing = dict[int, RawPosting]  # a stored job without a description -> how a check found it listed


def fill(db: Session, missing: Missing) -> list[JobPosting]:
    """Give stored jobs the descriptions this check read for them. What the AI had said from the title alone goes, its pay
    estimate too, so it looks at them again. Returns the ones that have a description now."""
    done = []
    for pid, raw in missing.items():
        p = db.get(JobPosting, pid)
        if p is not None and fill_in(p, raw):
            forget_review(p)
            done.append(p)
    if missing:
        log.info("Read %d descriptions that were missing; %d jobs still wait for theirs", len(done), len(missing) - len(done))
    return done


def read_now(db: Session, user: User, p: JobPosting, llm: LLM | None, keep_review: bool = False) -> None:
    """The description of a job you've opened, from its own site (for a job from an alert email: the same job on the
    company's site), stored with it. If the AI had judged the job by its title, it reviews it again."""
    if p.description:
        return
    src, url, eid = where_to_ask(p) or (p.source, None, None)
    if not url or not S.describable(src):
        raise Invalid("Job Tracker has only this job's title and place: where it was found says no more. Open it to read the rest.")
    where = site_name(S.kind_of(src), p.company)
    try:
        said = S.describe(src, url, eid, where)
    except (DiscoveryError, httpx.HTTPError, *S.BAD_DATA) as e:
        if S.still_open(src, url, eid) is False:
            raise NoAnswer(f"{where} no longer has this job. Press Mark as closed to take it off your list.") from e
        raise NoAnswer(str(e) if isinstance(e, DiscoveryError) else f"{where} didn't answer. Try again, or open the job.") from e
    if not take(db, user, p, said, llm, keep_review):
        raise NoAnswer(f"{where} sent no description. Open the job to read it there.")


def put_in(p: JobPosting, said: S.Details) -> bool:
    """What the job's own site says about it. Its description also takes the place of a shorter one, from a page that only lists
    the job. Returns whether there's a new description."""
    text = said.get("description") or ""
    if len(text) > len(p.description or ""):
        p.description = None
    return fill_in(p, RawPosting(p.source, p.title, p.company or "", location=said.get("location"), description=text))


def take(db: Session, user: User, p: JobPosting, said: S.Details, llm: LLM | None, keep_review: bool = False) -> bool:
    """Store what the job's own site says about it. If the AI had judged it by what was known before, it reviews it again, unless
    you want to keep that (`keep_review`). Returns whether there was a new description."""
    if not put_in(p, said):
        db.commit()
        return False
    judged = p.ai_score is not None and not keep_review
    if not keep_review:
        forget_review(p)
    score(db, user, preferences_of(db, user), [p])
    db.commit()  # before the AI is asked: its answer can take a while, and nothing else could be saved meanwhile
    if llm and judged:
        ai_rerank_one(db, user, llm, p)
        db.commit()
    return True


def try_now(db: Session, user: User, p: JobPosting) -> None:
    """The same, for something that can do without: a job you add to your pipeline is added either way, but tailoring
    a resume for it needs the description. What the AI said about it goes along."""
    with suppress(Problem):
        read_now(db, user, p, None, keep_review=True)
