"""Notifications to your devices: new strong matches found by a scheduled check, and a test from Settings."""

from __future__ import annotations

import json
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..models import JobPosting, PushSubscription, User
from ..user_settings import preferences_of
from . import webpush
from .filters import posting_visible
from .matching import display_score
from .pay import in_short

log = logging.getLogger("uvicorn.error")
LISTED = 3  # matches named in one notification
TITLE = 60  # and so many letters of a title: some go on for 100, and a phone would show no pay


def strong_new_matches(db: Session, user: User, ids: list[int]) -> list[tuple[JobPosting, float]]:
    """Of these postings, the ones the Discover page would show as reaching your minimum score, best first. Not one that its own site
    already says is gone."""
    if not ids:
        return []
    prefs = preferences_of(db, user)
    rows = db.scalars(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.id.in_(ids),
                                               JobPosting.status == "new"))
    scored = [(p, display_score(p, prefs)) for p in rows if posting_visible(p, prefs) and not p.gone]
    return sorted([(p, s) for p, s in scored if s >= prefs.min_score], key=lambda x: (-x[1], x[0].id))


def _line(p: JobPosting, score: float) -> str:
    """ "Acme — Software Engineer (82) · ₹12–18 LPA", with the pay as on the job's row: an estimate says that it's one."""
    title = p.title if len(p.title) <= TITLE else p.title[: TITLE - 1].rstrip() + "…"
    return f"{p.company} — {title} ({round(score)})" + (f" · {in_short(p.pay)}" if p.pay else "")


def matches_message(matches: list[tuple[JobPosting, float]]) -> dict:
    n = len(matches)
    lines = [_line(p, s) for p, s in matches[:LISTED]]
    if n > LISTED:
        lines.append(f"and {n - LISTED} more")
    return {"title": f"{n} new strong match{'' if n == 1 else 'es'}", "body": "\n".join(lines), "url": "/discover",
            "tag": "matches"}


def send_to_user(db: Session, user: User, message: dict, *, topic: str | None = None,
                 only_id: int | None = None) -> dict:
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id)).all()
    if only_id is not None:
        subs = [s for s in subs if s.id == only_id]
    payload = json.dumps(message, ensure_ascii=False).encode()
    sent, errors = 0, []
    for sub in subs:
        r = webpush.send(sub.endpoint, sub.p256dh, sub.auth, payload, topic=topic)
        name = sub.label or "A device"
        if r.ok:
            sub.last_sent_at, sub.last_error = utcnow(), None
            sent += 1
        elif r.gone:
            db.delete(sub)  # notifications were turned off in the browser, or the subscription expired
            errors.append(f"{name} no longer accepts notifications, so it was removed. Turn them on there again.")
        else:
            sub.last_error = r.error[:300]
            errors.append(f"{name}: {r.error}")
    db.commit()
    return {"sent": sent, "failed": len(errors), "errors": errors}


def notify_new_matches(db: Session, user: User, ids: list[int]) -> int:
    """After a scheduled check: one notification naming the new strong matches, if any and if a device wants them."""
    if not db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == user.id).limit(1)):
        return 0
    if not preferences_of(db, user).notify_matches:
        return 0
    matches = strong_new_matches(db, user, ids)
    if not matches:
        return 0
    result = send_to_user(db, user, matches_message(matches), topic="matches")
    for e in result["errors"]:
        log.warning("Notification not delivered: %s", e)
    return result["sent"]
