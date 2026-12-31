"""What Discover lists: which stored jobs are on each tab, in what order, and the numbers around them.

The website asks for one page at a time. Everything that needs the whole tab therefore happens here: sorting, the "where
from" filter, the minimum score and pay, and the counts. The sidebar's badge counts the same rows, so the two always agree.
"""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from typing import Literal
from weakref import WeakKeyDictionary

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, aliased

from ..db import last_change
from ..models import JobPosting, User
from ..user_settings import Preferences
from .filters import fits_search, is_unverified, left_out, origin_of, posted_on
from .fit import is_internship
from .matching import awaits_review, display_score
from .pay import at_most, is_estimate, yearly_inr
from .same import COPY

Row = tuple[JobPosting, float]  # a job and its score
Origin = Literal["company", "alerts", "boards"]  # filters.origin_of
Sort = Literal["match", "pay", "newest"]
# The jobs reaching the minimum score, the ones below it the AI hasn't reviewed yet, or all the ones below it.
Group = Literal["matches", "waiting", "below"]


@dataclass
class Tab:
    rows: list[Row]  # best match first
    hidden: list[tuple[str, str]]  # where the ones are from that would be here too, and why you leave them out (filters.left_out)


def on_tab(db: Session, user: User, prefs: Preferences, status: str = "new", q: str | None = None) -> Tab:
    """Every job on a tab with its score, best match first. status: a stored status ("new", "saved", "added",
    "dismissed"), "closed" (taken down, wherever you'd put it, except ones you dismissed), "unverified" (new, but no
    check has confirmed it lately) or "all". A job is there once, however many sites list it (same.py), and q finds it by what
    any of them says."""
    stmt = select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.status != COPY)
    if status == "closed":
        stmt = stmt.where(JobPosting.closed_at.is_not(None), JobPosting.status.not_in(("dismissed", "expired")))
    elif status != "all":
        stmt = stmt.where(JobPosting.status == ("new" if status == "unverified" else status))
        if status in ("new", "unverified"):
            stmt = stmt.where(JobPosting.closed_at.is_(None))
    if q and q.strip():
        like, copy = f"%{q.strip()}%", aliased(JobPosting)
        found, elsewhere = (p.title.ilike(like) | p.company.ilike(like) | p.location.ilike(like) for p in (JobPosting, copy))
        stmt = stmt.where(found | JobPosting.id.in_(select(copy.same_as).where(copy.status == COPY, elsewhere)))
    jobs = list(db.scalars(stmt))
    hidden: list[tuple[str, str]] = []
    if status in ("new", "unverified"):  # these follow your current settings: jobs that no longer fit them drop off
        fit = [(p, left_out(p, prefs)) for p in jobs if is_unverified(p) == (status == "unverified") and fits_search(p, prefs)]
        hidden = [(origin_of(p.source), why) for p, why in fit if why]
        jobs = [p for p, why in fit if why is None]
    return Tab(sorted(((p, display_score(p, prefs)) for p in jobs), key=lambda row: (-row[1], row[0].id)), hidden)


_kept: WeakKeyDictionary[Engine, dict[int, tuple[tuple, Tab]]] = WeakKeyDictionary()  # by database and account
_making = Lock()


def tab_to_show(db: Session, user: User, prefs: Preferences, status: str = "new", q: str | None = None) -> Tab:
    """The same, to look at and not to change. New is worked out from every stored job, which takes a while, and the page, the menu and
    the Board ask for it at the same moment. So it's made once and kept, until something is written to the database or the hour is
    over: a last day passes at midnight, and a job gets too old. The rows belong to no session."""
    engine = db.get_bind().engine
    if status != "new" or (q and q.strip()) or last_change(engine) is None:
        return on_tab(db, user, prefs, status, q)
    with _making:
        now = (last_change(engine), f"{datetime.now():%Y-%m-%d %H}")  # before it's made: what's written meanwhile makes it anew
        mine = _kept.setdefault(engine, {})
        if user.id not in mine or mine[user.id][0] != now:
            with Session(engine, autoflush=False, expire_on_commit=False) as own:
                mine[user.id] = now, on_tab(own, user, prefs)
        return mine[user.id][1]


@dataclass
class Page:
    rows: list[Row]
    total: int  # in the group, all pages together
    counts: dict[str, int]  # on the tab by origin, plus "all", whichever origin is asked for
    waiting: int  # below the minimum score, and the AI hasn't reviewed them yet
    reviewed_below: int  # below it for good: reviewed, or asking for more experience than your level
    hidden: dict[str, int]  # not listed at all, because you leave them out: how many, by why
    pays_less: int  # reaching the minimum score, but not the minimum pay
    by_estimate: int  # how many of those by an estimate alone


def pays_less(p: JobPosting, least: float) -> bool:
    """Whether a job pays less than so many lakhs a year, even at the top of its range, as far as anybody says: one whose pay isn't
    known doesn't. Nor does an internship, whose stipend isn't a year's pay."""
    top = at_most(p.pay)
    return top is not None and top < least and not is_internship(p.title, p.description)


def page_of(tab: Tab, prefs: Preferences, *, min_score: float = 0, min_pay: float = 0, group: Group = "matches",
            origin: Origin | None = None, sort: Sort = "match", offset: int = 0, limit: int | None = 50) -> Page:
    """One page of a tab, or all of it with no limit. min_pay is in lakhs of rupees a year."""
    rows, hidden = tab.rows, tab.hidden
    by_origin = Counter(origin_of(p.source) for p, _ in rows)
    counts = {"all": len(rows), **{o: by_origin[o] for o in ("company", "alerts", "boards")}}
    if origin:
        rows = [row for row in rows if origin_of(row[0].source) == origin]
        hidden = [(source, why) for source, why in hidden if source == origin]
    less = [p for p, score in rows if score >= min_score and pays_less(p, min_pay)]
    rows = [row for row in rows if not pays_less(row[0], min_pay)]
    below = [row for row in rows if row[1] < min_score]
    waiting = [row for row in below if awaits_review(row[0], prefs)]
    chosen = {"matches": [row for row in rows if row[1] >= min_score], "waiting": waiting, "below": below}[group]
    # The rows come best match first, and sorting keeps that order among equals.
    if sort == "pay":
        chosen = sorted(chosen, key=lambda row: yearly_inr(row[0].pay), reverse=True)
    elif sort == "newest":
        chosen = sorted(chosen, key=lambda row: posted_on(row[0]) or row[0].fetched_at, reverse=True)
    return Page(rows=chosen[offset:][:limit], total=len(chosen), counts=counts, waiting=len(waiting),
                reviewed_below=len(below) - len(waiting), hidden=dict(Counter(why for _, why in hidden)),
                pays_less=len(less), by_estimate=sum(is_estimate(p.pay) for p in less))


def matches(db: Session, user: User, prefs: Preferences) -> list[Row]:
    """What Discover opens with: the jobs on New that reach your minimum score, without the ones that pay less than its slider starts
    at. The menu and the Board count them, and a notification names the new ones."""
    return page_of(tab_to_show(db, user, prefs), prefs, min_score=prefs.min_score, min_pay=prefs.min_pay, limit=None).rows
