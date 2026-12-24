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
from .matching import ai_rerank_one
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
            p.ai_score, p.ai_summary, p.ai_reasons, p.ai_gaps = None, None, [], []
            if p.pay and p.pay["source"] == "ai":
                p.pay = None
            done.append(p)
    if missing:
        log.info("Read %d descriptions that were missing; %d jobs still wait for theirs", len(done), len(missing) - len(done))
    return done


def read_now(db: Session, user: User, p: JobPosting, llm: LLM | None) -> None:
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
    if not fill_in(p, RawPosting(src, p.title, p.company or "", location=said.get("location"), description=said.get("description"))):
        raise NoAnswer(f"{where} sent no description. Open the job to read it there.")
    score(db, user, preferences_of(db, user), [p])
    db.commit()  # before the AI is asked: its answer can take a while, and nothing else could be saved meanwhile
    if llm and p.ai_score is not None:
        ai_rerank_one(db, user, llm, p)
        db.commit()


def try_now(db: Session, user: User, p: JobPosting) -> None:
    """The same, for something that can do without: a job you add to your pipeline is added either way, but tailoring
    a resume for it needs the description."""
    with suppress(Problem):
        read_now(db, user, p, None)
