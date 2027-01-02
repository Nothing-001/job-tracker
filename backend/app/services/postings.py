"""Storing postings: how duplicates are recognised, filling in pay a later check finds, the two ways postings arrive
outside a check (job-alert emails and links or text you import), and adding one to the Board."""

import logging
import re
from collections.abc import Iterable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import date, timedelta
from urllib.parse import parse_qsl

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..clock import utcnow
from ..job_pages import is_a_posting, same_link, takes_applications
from ..llm import LLM, LLMError
from ..models import Application, JobPosting, StatedPay, Status, User
from ..pipeline import guess_role_type, new_application
from ..textutil import html_to_text, norm_company, norm_text
from ..user_settings import Preferences, get_user_settings, preferences_of
from . import pay_estimates, same
from . import sources as S
from .filters import ENGINEERING_TITLE, company_source, filter_reason, last_day, listed_on, origin_of
from .fit import is_internship, non_tech, remote_open_to_india, stated_years
from .matching import ai_rerank_one, display_score, forget_review, keyword_scores, resume_text_for
from .pay import Pay, bears_out, comes_before, gives_way, parse_pay, said_by
from .ranking import score as rank
from .ranking import score_new
from .sources import DiscoveryError, RawPosting, is_indian

log = logging.getLogger("uvicorn.error")


# ------------------------------------------------------------------ recognising the same job twice
def dedupe_key(company: str, title: str, location: str | None, url: str | None) -> str:
    key = f"{norm_company(company)}|{norm_text(title)}|{norm_text(location)}"
    if key.startswith("|") and url:
        key = "url|" + (url_key(url) or url)  # keeps job-id parameters, like the link index
    return key[:400]


# Query parameters that name the job itself (Indeed's click links, Greenhouse embeds...): kept in a link's key, so two
# jobs behind the same path stay apart. Everything else in a query (tracking, sorting) is dropped.
_JOB_ID_PARAMS = frozenset({"jk", "vjk", "gh_jid", "jobid", "job_id", "jid", "id", "currentjobid", "pid", "req", "reqid"})


def url_key(url: str | None) -> str | None:
    """A link without scheme, www, fragment or tracking parameters, so the same job's links compare equal."""
    if not url:
        return None
    base, _, query = url.split("#")[0].partition("?")
    names = _JOB_ID_PARAMS | {"token"} if base.endswith("/embed/job_app") else _JOB_ID_PARAMS  # Greenhouse's form in a company's own page
    ids = sorted(f"{k.lower()}={v}" for k, v in parse_qsl(query) if k.lower() in names and v)
    key = re.sub(r"^https?://(www\.)?", "", base).rstrip("/").lower()
    return ((key + "?" + "&".join(ids)) if ids else key)[:500] or None


def key_of(raw: RawPosting) -> str:
    """What a posting is stored under: its company, title and place, and the link where that is the company's own posting. A company can have
    several openings with one title in one place, and each is a job (Texas Instruments had six Test Engineers on 1 Jan 2027). Nor is the
    company's link of a job dropped that a blog had first. Of a long link the end counts, where the number is."""
    key, search = dedupe_key(raw.company, raw.title, raw.location, raw.url), origin_of(raw.source) == "boards" and raw.source != "manual"
    link = url_key(raw.url)
    if link and (origin_of(raw.source) == "company" or (
            search and takes_applications(raw.url, raw.company) and is_a_posting(raw.url or "", raw.title, raw.company))):
        return f"{key[:250]}|{link[-149:]}"
    return key


type _Openings[T] = dict[str, dict[str, list[T]]]  # open on companies' own lists: company, title and place → each list that has some → which


def _namesakes[T](openings: _Openings[T], raw: RawPosting, key: str) -> list[T]:
    """The openings on a company's own list that a listing from somewhere else can be, going by company, title and place. On one list two links are
    two openings, and a search with the company's link says itself which one it found."""
    name, own = dedupe_key(raw.company, raw.title, raw.location, raw.url), origin_of(raw.source) == "company"
    lists = openings.get(name, {})
    return [] if raw.source in lists or (key != name and not own) else list(dict.fromkeys(x for some in lists.values() for x in some))


def role_key(company: str | None, title: str | None) -> tuple[str, str]:
    """Company and title alone: how a job put up again (often with a new link and date) is recognised."""
    return norm_company(company), norm_text(title)


UNSEEN = 25  # what a title counts for until the AI has looked at it: about the middle of those it has (JobPosting.title_score)


@dataclass
class PostingIndex:
    """What's already stored, loaded once per check: each posting by link and by key, companies' own openings by name, which ones lack
    stated pay or, on your lists, a description, and closed postings by company and title (to spot reposts). Also collects
    which other sources list a stored job, written in one go by `save_sightings`. Whether two postings with other links and
    words are one job is decided once they're stored (same.py)."""

    by_key: dict[str, int] = field(default_factory=dict)
    by_url: dict[str, int] = field(default_factory=dict)
    openings: _Openings[int] = field(default_factory=dict)
    copies: dict[str, int] = field(default_factory=dict)  # another listing of a job (same.py), by its link and its key
    payless: set[int] = field(default_factory=set)
    undescribed: dict[int, int] = field(default_factory=dict)  # and what the AI made of its title, 0-100
    closed: dict[tuple[str, str], int] = field(default_factory=dict)
    sightings: dict[int, set[str]] = field(default_factory=dict)
    # Postings picked to be stored in this check, not yet in the database: their dedupe key and link, each mapped
    # to the dedupe key they were picked under, and the other sources that listed them meanwhile.
    pending: dict[str, str] = field(default_factory=dict)
    pending_openings: _Openings[str] = field(default_factory=dict)
    pending_seen: dict[str, set[str]] = field(default_factory=dict)

    @classmethod
    def load(cls, db: Session, user: User) -> "PostingIndex":
        ix = cls()
        rows = db.execute(
            select(JobPosting.id, JobPosting.source, JobPosting.same_as, JobPosting.dedupe_key, JobPosting.url, JobPosting.twin_url, JobPosting.pay,
                   JobPosting.closed_at, JobPosting.company, JobPosting.title, JobPosting.location, JobPosting.status,
                   (func.coalesce(JobPosting.description, "") == "").label("no_text"),
                   func.coalesce(JobPosting.ai_score, JobPosting.title_score, UNSEEN).label("by_title"))
            .where(JobPosting.user_id == user.id).order_by(JobPosting.id)
        )
        for row in rows:
            copy = row.status == same.COPY
            pid, uk = row.same_as if copy else row.id, url_key(row.url)
            ix.by_key[row.dedupe_key] = pid
            if uk:
                ix.by_url[uk] = pid
            if twin := url_key(row.twin_url):
                ix.by_url.setdefault(twin, pid)  # an alert's job on the company's own site, unless that's on the list itself
            if origin_of(row.source) == "company":
                name = dedupe_key(row.company, row.title, row.location, row.url)
                if row.closed_at is None:
                    ix.openings.setdefault(name, {}).setdefault(row.source, []).append(pid)
                else:
                    ix.by_key.setdefault(name, pid)  # what other sites go on listing of it isn't new
            if copy:
                ix.copies |= {k: row.id for k in (row.dedupe_key, uk) if k}
                continue
            if gives_way(row.pay):
                ix.payless.add(pid)
            if row.closed_at is not None:
                ix.closed[role_key(row.company, row.title)] = pid  # the newest closed copy wins
            elif row.no_text and row.status in LISTED:
                ix.undescribed[pid] = row.by_title
        return ix

    def find(self, raw: RawPosting, key: str | None = None) -> int | None:
        """The stored job this one is, if any: the same link, or else the same company, title and place, unless its company lists both."""
        uk, key = url_key(raw.url), key or key_of(raw)
        return (self.by_url.get(uk) if uk else None) or next(iter(_namesakes(self.openings, raw, key)), None) or self.by_key.get(key)

    def _picked(self, raw: RawPosting, key: str) -> str | None:
        """The key this job was picked under earlier in this check, if it was."""
        uk = url_key(raw.url)
        return self.pending.get(key) or (self.pending.get(uk) if uk else None) or next(iter(_namesakes(self.pending_openings, raw, key)), None)

    def known(self, raw: RawPosting, key: str) -> bool:
        """Stored already, or picked to be stored earlier in this check."""
        return self.find(raw, key) is not None or self._picked(raw, key) is not None

    def claim(self, raw: RawPosting, key: str) -> None:
        """Mark a posting as about to be stored, so a second listing of it in the same check is skipped."""
        self.pending[key] = key
        if uk := url_key(raw.url):
            self.pending[uk] = key
        if origin_of(raw.source) == "company":
            self.pending_openings.setdefault(dedupe_key(raw.company, raw.title, raw.location, raw.url), {}).setdefault(raw.source, []).append(key)

    def also_for(self, raw: RawPosting, key: str) -> list[str] | None:
        """For a posting being stored: the other sources that listed it in this check."""
        picked = self._picked(raw, key)
        others = self.pending_seen.get(picked, set()) - {raw.source} if picked else set()
        return sorted(others) or None

    def seen_again(self, db: Session, raw: RawPosting, key: str) -> int | None:
        """A job listed again: note the source, and for a stored one take the pay its listing now states. Returns the stored job,
        unless this is another listing of it: that and its card are confirmed, and what it says is its own. So are all openings of a
        company that this can be, where it has several: what it says can't be told to be one's."""
        pid = self.find(raw, key)
        if pid is None:
            if picked := self._picked(raw, key):
                self.pending_seen.setdefault(picked, set()).add(raw.source)
            return None
        if copy := self.copies.get(url_key(raw.url) or "") or self.copies.get(key):
            self.sightings.setdefault(copy, set())
            self.sightings.setdefault(pid, set())
            return None
        namesakes = [] if self.by_url.get(url_key(raw.url) or "") else _namesakes(self.openings, raw, key)
        for one in namesakes or [pid]:
            self.sightings.setdefault(one, set()).add(raw.source)
        if len(namesakes) > 1:
            return None
        if pid in self.payless and (pay := pay_of(raw) if listed_on(raw) else raw.pay):  # a company's texts are many, and read when stored
            jp = db.get(JobPosting, pid)
            if jp and comes_before(pay, jp.pay):
                jp.pay = pay
                if pay.source == "posting":
                    self.payless.discard(pid)
        return pid

    def repost_of(self, raw: RawPosting) -> int | None:
        return self.closed.get(role_key(raw.company, raw.title))


def save_sightings(db: Session, ix: PostingIndex) -> None:
    """Add the sources a check found stored jobs on to each job's also_on list (its own source left out). Being listed there
    confirms the job, also when its own site can't be read, and brings back one that had expired."""
    if not ix.sightings:
        return
    for jp in db.scalars(select(JobPosting).where(JobPosting.id.in_(list(ix.sightings)))):
        jp.seen_at = utcnow()
        if jp.status == "expired":
            jp.status = "new"
        have = set(jp.also_on or [])
        add = ix.sightings[jp.id] - have - {jp.source}
        if add:
            jp.also_on = sorted(have | add)
    ix.sightings.clear()


# ------------------------------------------------------------------ storing
def pay_of(raw: RawPosting, place: str | None = None) -> Pay | None:
    """What a posting says it pays: in the company's own salary field, or in its text. A site that only lists the job fills the field in
    itself, and that's only its word unless the text bears it out. A prediction comes last. `place` is the job's when `raw` has none."""
    site = listed_on(raw)
    if raw.pay and raw.pay.source == "posting" and not site:
        return raw.pay  # its text is only worked out when it's needed
    said = parse_pay(raw.description, in_india=raw.india_checked or remote_open_to_india(raw.location or place or ""))
    if raw.pay is None or raw.pay.source != "posting":
        return said or raw.pay
    return raw.pay if bears_out(said, raw.pay) else said or said_by(raw.pay, site)


def store(db: Session, user: User, raw: RawPosting, key: str, ix: PostingIndex | None = None) -> JobPosting:
    """Add a new posting (not yet flushed), trimming every field to its column. With an index, a job put up again
    after it closed is linked to its earlier posting."""
    jp = JobPosting(
        user_id=user.id,
        source=raw.source,
        external_id=(raw.external_id or None) and str(raw.external_id)[:120],
        dedupe_key=key,
        url=raw.url[:1000] if raw.url and raw.url.startswith(("http://", "https://")) else None,
        title=raw.title.strip()[:300],
        company=(raw.company or "").strip()[:200],
        location=(raw.location or None) and raw.location.strip()[:200],
        description=(raw.description or None) and raw.description[:20000],
        posted_at=raw.posted_at,
        status="new",
        repost_of=ix.repost_of(raw) if ix else None,
        also_on=ix.also_for(raw, key) if ix else None,
    )
    jp.pay = pay_of(raw)
    db.add(jp)
    return jp


LISTED = ("new", "saved")  # the statuses of a job you haven't decided on


def score(db: Session, user: User, prefs: Preferences, these: list[JobPosting], all_again: bool = False) -> None:
    """Give postings that are new, or just got their text, their keyword score and your ranker's. How rare a word is, is
    judged among every job on your lists. all_again scores those again too: after a check has changed what's rare."""
    db.flush()
    listed = list(db.scalars(select(JobPosting).where(
        JobPosting.user_id == user.id, JobPosting.status.in_(LISTED), JobPosting.closed_at.is_(None))))
    keyword_scores(resume_text_for(db, user), prefs, listed if all_again else these, among=listed)
    score_new(db, user, prefs, these)
    if all_again:
        rank(listed, prefs, get_user_settings(db, user).ranking)
        db.flush()


PAY_DAYS = 365  # how long a pay figure counts after a check last saw it


def keep_stated_pay(db: Session, user: User, raws: Iterable[RawPosting], roles: list[str]) -> None:
    """Keep what engineering jobs in India pay, where the posting states it in rupees. Also of jobs that don't fit your
    search: what a company pays someone with 5 years says something about what it pays a fresher."""
    kept = {row.key: row for row in db.scalars(select(StatedPay).where(StatedPay.user_id == user.id))}
    for raw in raws:
        title, company = (raw.title or "").strip(), (raw.company or "").strip()  # a site can leave either out
        engineering = ENGINEERING_TITLE.search(title) and not non_tech(title, roles)
        if not engineering or not (raw.india_checked or is_indian(raw.location)):
            continue
        pay = pay_of(raw)
        if pay is None or pay.source not in ("posting", "listing") or pay.currency != "INR":
            continue
        if is_internship(title, raw.description) and not is_internship(title):
            continue  # a stipend, which would pass for a job's pay: only the title is kept
        key = dedupe_key(company, title, raw.location, raw.url)
        row = kept.get(key)
        if row is None:
            row = kept[key] = StatedPay(user_id=user.id, key=key, company=company[:200], title=title[:300])
            db.add(row)
        row.years, row.pay, row.seen_at = stated_years(raw.description), pay, utcnow()
    db.flush()
    db.execute(delete(StatedPay).where(StatedPay.user_id == user.id, StatedPay.seen_at < utcnow() - timedelta(days=PAY_DAYS)))


# ------------------------------------------------------------------ job-alert emails
def add_postings(db: Session, user: User, raws: list[RawPosting], prefs: Preferences | None = None) -> list[JobPosting]:
    """Store new postings from job-alert emails (skipping duplicates and ones that fail your filters). Returns the jobs you didn't
    have."""
    prefs = prefs or preferences_of(db, user)
    ix = PostingIndex.load(db, user)
    new: list[JobPosting] = []
    for raw in raws:
        company = company_source(raw.source)
        # Alerts are already the searches you set up, so only seniority/keyword/age filters apply to them.
        if filter_reason(raw, prefs, company, check_location=company):
            continue
        key = key_of(raw)
        if ix.known(raw, key):
            ix.seen_again(db, raw, key)
            continue
        ix.claim(raw, key)
        new.append(store(db, user, raw, key, ix))
    save_sightings(db, ix)
    score(db, user, prefs, new)
    return same.put_together(db, user, prefs, new)


# ------------------------------------------------------------------ links and text you import
def safe_fetch(url: str, max_bytes: int = 2_000_000) -> tuple[str, str]:
    """Fetch a public web page, re-checking every redirect hop. Returns (final_url, visible_text)."""
    final, body, encoding = S.safe_get(url, ("html", "text"), max_bytes)
    return final, html_to_text(body.decode(encoding or "utf-8", errors="replace"))


def _have_already(db: Session, user: User, raw: RawPosting, key: str) -> JobPosting | None:
    """The stored job an import is another copy of: the same link (or, for a job from an alert email, the same link on
    the company's own site), else the same company, title and place. Of another listing of a job, the job's card."""
    links = db.execute(select(JobPosting.id, JobPosting.url, JobPosting.twin_url).where(
        JobPosting.user_id == user.id, or_(JobPosting.url.is_not(None), JobPosting.twin_url.is_not(None))
    ).order_by(JobPosting.id.desc())) if raw.url else ()
    found = next((pid for pid, url, twin in links if same_link(url, raw.url) or same_link(twin, raw.url)), None)
    by_name = or_(JobPosting.dedupe_key == key, JobPosting.dedupe_key.startswith(f"{key[:250]}|", autoescape=True))
    jp = db.scalar(select(JobPosting).where(JobPosting.user_id == user.id, by_name if found is None else JobPosting.id == found)
                   .order_by(JobPosting.closed_at.is_not(None), JobPosting.id).limit(1))
    return jp and same.card_of(db, jp)


def fill_in(jp: JobPosting, raw: RawPosting) -> bool:
    """Give a stored job what another look at it brought and it lacks: an alert email names a job without describing it,
    and so do many sites' lists. Nothing it has is replaced, except pay from elsewhere by the pay the job states, and
    "India" by the place. True when the description is new, so the job is worth scoring again."""
    described = bool(raw.description) and not (jp.description or "").strip()
    if described:
        jp.description = (raw.description or "")[:20000]
    if raw.location and (jp.location or "India") == "India":
        jp.location = raw.location.strip()[:200]
    pay = pay_of(raw, jp.location)
    if pay and comes_before(pay, jp.pay):
        jp.pay = pay
    return described


def _review_import(db: Session, user: User, llm: LLM, jp: JobPosting) -> None:
    ai_rerank_one(db, user, llm, jp)
    db.commit()
    if not jp.pay:
        with suppress(LLMError):  # the next check asks again
            pay_estimates.estimate(db, user, llm, [jp])
    db.commit()


def import_posting(
    db: Session, user: User, llm: LLM | None, url: str | None, text: str | None, company_hint: str | None
) -> JobPosting:
    """Store the job behind a link, or in text you paste. One you have already is brought back to New instead, with
    whatever it was missing."""
    page_url = url
    if url:
        page_url, text = safe_fetch(url)
        if len(text) < 300:
            raise DiscoveryError(
                "Couldn't read a job description on that page (it may need a login or JavaScript). Paste the text "
                "instead."
            )
    if not text or len(text.strip()) < 100:
        raise DiscoveryError("Paste the full job description (at least a few lines).")
    title = company = location = ""
    description = text.strip()[:20000]
    if llm:
        try:
            jd = llm.ask(P.BASE_SYSTEM, P.jd_prompt(text, page_url), M.JDOut, "job page", "light")
            title, company, location = jd.title, jd.company, jd.location
            description = jd.description or description
        except LLMError as e:
            log.warning("AI job extraction failed: %s", e)
    if not title:
        title = next((line.strip() for line in text.splitlines() if 3 < len(line.strip()) < 120), "Imported job")
    company = company or (company_hint or "").strip() or "Unknown company"
    raw = RawPosting(source="manual", title=title, company=company, location=location or None, url=page_url, description=description)
    key = dedupe_key(raw.company, raw.title, raw.location, raw.url)
    jp = _have_already(db, user, raw, key)
    if jp is None:
        jp = store(db, user, raw, key, PostingIndex.load(db, user))
    else:
        if jp.status in ("dismissed", "expired"):
            jp.status = "new"
        if not fill_in(jp, raw):
            db.commit()
            return jp
        forget_review(jp)
    prefs = preferences_of(db, user)
    score(db, user, prefs, [jp])
    same.put_together(db, user, prefs)
    db.commit()  # stored before the AI is asked: its answer can take a while, and nothing else could be saved meanwhile
    if llm:
        _review_import(db, user, llm, jp)
    return jp


# ------------------------------------------------------------------ from Discover to the Board
# Sources the Board has a name for. Any other careers site is "company_site" there, and the rest is "discover".
_NAMED_ON_BOARD = ("greenhouse", "lever", "workday", "linkedin", "naukri", "wellfound", "instahyre", "unstop", "email")


def _board_source(source: str) -> str:
    kind, _, key = source.partition(":")
    name = key if kind == "alert" else kind
    if name in _NAMED_ON_BOARD:
        return name
    return "company_site" if kind in S.PLATFORMS else "discover"


def add_to_board(db: Session, p: JobPosting, prefs: Preferences) -> Application:
    """The posting as an application on your wishlist, or the application it already became."""
    app = db.get(Application, p.application_id) if p.application_id else None
    if app is not None:
        return app
    day = last_day(p)
    app = new_application(
        p.user_id, "created", "Added from Discover",
        company=p.company or "Unknown company",
        role=p.title,
        role_type=guess_role_type(p.title),
        location=p.location,
        source=_board_source(p.source),
        job_url=p.twin_url or p.url,  # the company's own page, where the form is
        jd_text=p.description,
        deadline=day if day and day >= date.today() else None,
        status=Status.wishlist,
        notes=f"Match {round(display_score(p, prefs))}/100. {p.ai_summary or ''}".strip(),
    )
    db.add(app)
    db.flush()
    p.status, p.application_id = "added", app.id
    db.commit()
    db.refresh(app)
    return app


def take_off_board(db: Session, app: Application) -> None:
    """Delete an application. The job it was made from goes back to New, as if you'd never added it."""
    db.execute(update(JobPosting).where(JobPosting.application_id == app.id).values(status="new", application_id=None))
    db.delete(app)
    db.commit()
