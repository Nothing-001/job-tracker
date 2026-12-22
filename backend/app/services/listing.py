"""What Discover lists: which stored jobs are on each tab, in what order, and the numbers around them.

The website asks for one page at a time. Everything that needs the whole tab therefore happens here: sorting, the "where
from" filter, the minimum score and the counts. The sidebar's badge counts the same rows, so the two always agree.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import JobPosting, User
from ..user_settings import Preferences
from .filters import fits_settings, is_unverified, origin_of, posting_visible
from .matching import awaits_review, display_score
from .pay import yearly_inr

Row = tuple[JobPosting, float]  # a job and its score
Origin = Literal["company", "alerts", "boards"]  # filters.origin_of
Sort = Literal["match", "pay", "newest"]
# The jobs reaching the minimum score, the ones below it the AI hasn't reviewed yet, or all the ones below it.
Group = Literal["matches", "waiting", "below"]


def on_tab(db: Session, user: User, prefs: Preferences, status: str = "new", q: str | None = None) -> list[Row]:
    """Every job on a tab with its score, best match first. status: a stored status ("new", "saved", "added",
    "dismissed"), "closed" (taken down, wherever you'd put it, except ones you dismissed), "unverified" (new, but no
    check has confirmed it lately) or "all"."""
    stmt = select(JobPosting).where(JobPosting.user_id == user.id)
    if status == "closed":
        stmt = stmt.where(JobPosting.closed_at.is_not(None), JobPosting.status.not_in(("dismissed", "expired")))
    elif status != "all":
        stmt = stmt.where(JobPosting.status == ("new" if status == "unverified" else status))
        if status in ("new", "unverified"):
            stmt = stmt.where(JobPosting.closed_at.is_(None))
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(JobPosting.title.ilike(like) | JobPosting.company.ilike(like) | JobPosting.location.ilike(like))
    jobs = list(db.scalars(stmt))
    if status == "new":  # follow your current settings: jobs that no longer fit them (or went stale) drop off
        jobs = [p for p in jobs if posting_visible(p, prefs)]
    elif status == "unverified":  # they fit your settings, but their site isn't being read
        jobs = [p for p in jobs if fits_settings(p, prefs) and is_unverified(p)]
    return sorted(((p, display_score(p, prefs)) for p in jobs), key=lambda row: (-row[1], row[0].id))


@dataclass
class Page:
    rows: list[Row]
    total: int  # in the group, all pages together
    counts: dict[str, int]  # on the tab by origin, plus "all", whichever origin is asked for
    waiting: int  # below the minimum score, and the AI hasn't reviewed them yet
    reviewed_below: int  # below it for good: reviewed, or asking for more experience than your level


def page_of(rows: list[Row], prefs: Preferences, *, min_score: float = 0, group: Group = "matches",
            origin: Origin | None = None, sort: Sort = "match", offset: int = 0, limit: int = 50) -> Page:
    """One page of a tab (on_tab's rows)."""
    by_origin = Counter(origin_of(p.source) for p, _ in rows)
    counts = {"all": len(rows), **{o: by_origin[o] for o in ("company", "alerts", "boards")}}
    if origin:
        rows = [row for row in rows if origin_of(row[0].source) == origin]
    below = [row for row in rows if row[1] < min_score]
    waiting = [row for row in below if awaits_review(row[0], prefs)]
    chosen = {"matches": [row for row in rows if row[1] >= min_score], "waiting": waiting, "below": below}[group]
    # The rows come best match first, and sorting keeps that order among equals.
    if sort == "pay":
        chosen = sorted(chosen, key=lambda row: yearly_inr(row[0].pay), reverse=True)
    elif sort == "newest":
        chosen = sorted(chosen, key=lambda row: row[0].posted_at or row[0].fetched_at, reverse=True)
    return Page(rows=chosen[offset : offset + limit], total=len(chosen), counts=counts, waiting=len(waiting),
                reviewed_below=len(below) - len(waiting))
