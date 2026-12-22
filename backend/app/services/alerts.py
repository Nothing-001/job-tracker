"""Alerts: hear about it when something stops working, instead of finding out from a page that went stale.

Kinds of alert:
  gmail:<address>  Google stopped the connection; the inbox needs reconnecting.
  backup           The daily copy of the database failed, or the copy didn't pass its check.
  ai               Every AI provider failed during a scheduled job.
  ai-main          Claude Code failed (not a usage limit), so the free backups answered instead.
  discovery        A scheduled job check read nothing at all from its sources.

An alert opens with one notification, sends a reminder at most once a day while it stays open, and closes by
itself when the thing works again (or when you dismiss it). Settings shows the open ones.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..models import Alert, User
from ..user_settings import preferences_of
from .notify import send_to_user

log = logging.getLogger("uvicorn.error")
REMIND_EVERY = timedelta(hours=24)


def _topic(kind: str) -> str:
    # A push Topic is at most 32 characters of the URL-safe base64 alphabet, so kinds with addresses are hashed.
    return "alert-" + hashlib.sha1(kind.encode()).hexdigest()[:20]


def open_alert(db: Session, user: User, kind: str, title: str, detail: str = "", url: str = "/settings") -> Alert:
    """Open (or refresh) the alert of this kind, notifying your devices if it's new or the last notice is a day old."""
    now = utcnow()
    a = db.scalar(select(Alert).where(Alert.user_id == user.id, Alert.kind == kind, Alert.resolved_at.is_(None)))
    if a is None:
        a = Alert(user_id=user.id, kind=kind, title=title[:200], detail=detail[:500], url=url[:200],
                  first_at=now, last_at=now)
        db.add(a)
        log.warning("Alert: %s. %s", title, detail)
    else:
        a.title, a.detail, a.url, a.last_at = title[:200], detail[:500], url[:200], now
    db.commit()  # before the push services are asked, which can take a while each
    if preferences_of(db, user).notify_alerts and (a.notified_at is None or now - a.notified_at >= REMIND_EVERY):
        result = send_to_user(db, user, {"title": title, "body": detail[:300], "url": url, "tag": _topic(kind)},
                              topic=_topic(kind))
        if result["sent"]:
            a.notified_at = now
    db.commit()
    return a


def resolve(db: Session, user: User, kind: str) -> int:
    """Close the open alert of this kind (it works again). Returns how many were closed."""
    rows = db.scalars(select(Alert).where(Alert.user_id == user.id, Alert.kind == kind, Alert.resolved_at.is_(None))).all()
    for a in rows:
        a.resolved_at = utcnow()
        log.info("Alert cleared: %s", a.title)
    if rows:
        db.commit()
    return len(rows)


def active(db: Session, user: User) -> list[Alert]:
    return list(db.scalars(
        select(Alert).where(Alert.user_id == user.id, Alert.resolved_at.is_(None)).order_by(Alert.first_at.desc())
    ))
