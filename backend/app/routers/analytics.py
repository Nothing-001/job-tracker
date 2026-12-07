from collections import Counter, defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..db import get_db
from ..models import Application, Outcome, Status, User
from ..schemas import Analytics, RateRow, RoundTypeRow, TopicRow
from ..security import get_current_user

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

SHORTLIST_STATUSES = {Status.oa, Status.interviewing, Status.offer}


def _shortlisted(app: Application) -> bool:
    """Reached an OA or interview: either its status says so, or it has at least one round logged."""
    return app.status in SHORTLIST_STATUSES or len(app.rounds) > 0


def _rate_rows(apps: list[Application], key_fn) -> list[RateRow]:
    buckets: dict[str, list[Application]] = defaultdict(list)
    for a in apps:
        buckets[key_fn(a)].append(a)
    rows = []
    for key, group in buckets.items():
        applied = len(group)
        short = sum(_shortlisted(a) for a in group)
        offers = sum(a.status == Status.offer for a in group)
        rows.append(
            RateRow(
                key=key,
                applied=applied,
                shortlisted=short,
                offers=offers,
                shortlist_rate=round(short / applied, 3) if applied else 0.0,
            )
        )
    return sorted(rows, key=lambda r: (-r.applied, r.key))


def _resume_key(a: Application) -> str:
    """Tailored versions count toward the base version they came from."""
    r = a.resume_version
    if r is None:
        return "(none)"
    return r.parent.name if r.parent is not None else r.name


@router.get("", response_model=Analytics)
def analytics(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    all_apps = (
        db.scalars(
            select(Application).where(Application.user_id == user.id).options(selectinload(Application.rounds))
        )
        .unique()
        .all()
    )
    # Wishlist items haven't been sent anywhere, so they're excluded from rates.
    apps = [a for a in all_apps if a.status != Status.wishlist]

    by_status = Counter(a.status.value for a in all_apps)
    funnel = {
        "applied": len(apps),
        "shortlisted": sum(_shortlisted(a) for a in apps),
        "interviewed": sum(
            a.status in (Status.interviewing, Status.offer) or any(r.round_type.value != "oa" for r in a.rounds)
            for a in apps
        ),
        "offers": by_status.get(Status.offer.value, 0),
    }

    rt: dict[str, Counter] = defaultdict(Counter)
    topics: Counter = Counter()
    failed_topics: Counter = Counter()
    for a in apps:
        for r in a.rounds:
            rt[r.round_type.value][r.outcome.value] += 1
            for t in r.struggled_topics or []:
                topics[t] += 1
                if r.outcome == Outcome.failed:
                    failed_topics[t] += 1

    return Analytics(
        total=len(all_apps),
        by_status=dict(by_status),
        funnel=funnel,
        by_role_type=_rate_rows(apps, lambda a: a.role_type.value),
        by_resume=_rate_rows(apps, _resume_key),
        by_source=_rate_rows(apps, lambda a: a.source or "(unknown)"),
        rounds_by_type=sorted(
            (
                RoundTypeRow(round_type=k, cleared=c["cleared"], failed=c["failed"], pending=c["pending"])
                for k, c in rt.items()
            ),
            key=lambda r: -(r.cleared + r.failed + r.pending),
        ),
        top_struggled_topics=[
            TopicRow(topic=t, count=n, failed_count=failed_topics[t])
            for t, n in sorted(topics.items(), key=lambda kv: (-failed_topics[kv[0]], -kv[1], kv[0]))[:15]
        ],
    )
