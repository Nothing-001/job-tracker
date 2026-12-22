"""The Analytics page: how far your applications got, by role, resume and source, and the topics that tripped you up."""

from collections import Counter, defaultdict
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Application, Outcome, RoundType, Status, User
from ..schemas import Analytics, RateRow, RoundTypeRow, TopicRow

SHORTLIST_STATUSES = {Status.oa, Status.interviewing, Status.offer}


def _shortlisted(app: Application) -> bool:
    """Reached an OA or interview: either its status says so, or it has at least one round logged."""
    return app.status in SHORTLIST_STATUSES or len(app.rounds) > 0


def _interviewed(app: Application) -> bool:
    return app.status in (Status.interviewing, Status.offer) or any(r.round_type != RoundType.oa for r in app.rounds)


def _resume_name(app: Application) -> str:
    """Tailored versions count toward the base version they came from."""
    r = app.resume_version
    if r is None:
        return "(none)"
    return r.parent.name if r.parent is not None else r.name


def _rates(apps: list[Application], key: Callable[[Application], str]) -> list[RateRow]:
    groups: dict[str, list[Application]] = defaultdict(list)
    for a in apps:
        groups[key(a)].append(a)
    rows = []
    for name, group in groups.items():
        short = sum(_shortlisted(a) for a in group)
        rows.append(RateRow(key=name, applied=len(group), shortlisted=short,
                            offers=sum(a.status == Status.offer for a in group), shortlist_rate=round(short / len(group), 3)))
    return sorted(rows, key=lambda r: (-r.applied, r.key))


def _rounds(apps: list[Application]) -> list[RoundTypeRow]:
    by_type: dict[str, Counter[str]] = defaultdict(Counter)
    for a in apps:
        for r in a.rounds:
            by_type[r.round_type.value][r.outcome.value] += 1
    rows = [RoundTypeRow(round_type=t, cleared=c["cleared"], failed=c["failed"], pending=c["pending"])
            for t, c in by_type.items()]
    return sorted(rows, key=lambda r: -(r.cleared + r.failed + r.pending))


def _struggled_topics(apps: list[Application]) -> list[TopicRow]:
    """The 15 to work on first: the ones in rounds you failed, then the ones that came up most."""
    met: Counter[str] = Counter()
    failed: Counter[str] = Counter()
    for a in apps:
        for r in a.rounds:
            met.update(r.struggled_topics or [])
            if r.outcome == Outcome.failed:
                failed.update(r.struggled_topics or [])
    worst = sorted(met.items(), key=lambda kv: (-failed[kv[0]], -kv[1], kv[0]))[:15]
    return [TopicRow(topic=t, count=n, failed_count=failed[t]) for t, n in worst]


def summary(db: Session, user: User) -> Analytics:
    everything = list(db.scalars(
        select(Application).where(Application.user_id == user.id).options(selectinload(Application.rounds))
    ).unique())
    # Wishlist items haven't been sent anywhere, so they're excluded from rates.
    apps = [a for a in everything if a.status != Status.wishlist]
    by_status = Counter(a.status.value for a in everything)
    return Analytics(
        total=len(everything),
        by_status=dict(by_status),
        funnel={
            "applied": len(apps),
            "shortlisted": sum(_shortlisted(a) for a in apps),
            "interviewed": sum(_interviewed(a) for a in apps),
            "offers": by_status[Status.offer.value],
        },
        by_role_type=_rates(apps, lambda a: a.role_type.value),
        by_resume=_rates(apps, _resume_name),
        by_source=_rates(apps, lambda a: a.source or "(unknown)"),
        rounds_by_type=_rounds(apps),
        top_struggled_topics=_struggled_topics(apps),
    )
