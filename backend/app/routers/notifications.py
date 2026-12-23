"""Notifications: turning them on or off per device, a test, which kinds you get, and the open alerts."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..access import Db, Me, owned
from ..clock import utcnow
from ..models import Alert, PushSubscription, User
from ..ratelimit import limiter
from ..services import alerts, webpush
from ..services.notify import send_to_user
from ..user_settings import Preferences, Zone, get_user_settings, preferences_of

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


class KeysIn(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class SubscriptionIn(BaseModel):
    endpoint: str = Field(max_length=1000)
    keys: KeysIn
    label: str = Field(default="", max_length=120)


class EndpointIn(BaseModel):
    endpoint: str = Field(default="", max_length=1000)


class DeviceOut(BaseModel):
    id: int
    label: str
    endpoint: str
    created_at: datetime
    last_sent_at: datetime | None
    last_error: str | None


class NotifySettings(BaseModel):
    matches: bool = True  # new strong matches after a scheduled check
    alerts: bool = True  # something stopped working
    digest: bool = True  # the morning summary
    alert_setup: bool = True  # the daily nudge to set up job alerts, until they are
    digest_hour: int = Field(default=8, ge=0, le=23)
    time_zone: Zone = Field(default="", max_length=64)
    ghost_after_days: int = Field(default=28, ge=0, le=180)


class AlertOut(BaseModel):
    id: int
    kind: str
    title: str
    detail: str
    url: str
    first_at: datetime
    last_at: datetime
    notified_at: datetime | None


class NotificationsOut(BaseModel):
    public_key: str  # the browser subscribes with this
    devices: list[DeviceOut]
    settings: NotifySettings
    alerts: list[AlertOut]


# Which preference each of these settings is ("matches" is notify_matches there).
_PREFERENCE = {f: f if f in Preferences.model_fields else f"notify_{f}" for f in NotifySettings.model_fields}


def _status(db: Session, user: User) -> NotificationsOut:
    prefs = preferences_of(db, user)
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id).order_by(PushSubscription.id))
    return NotificationsOut(
        public_key=webpush.public_key(),
        devices=[DeviceOut.model_validate(s, from_attributes=True) for s in subs],
        settings=NotifySettings(**{f: getattr(prefs, name) for f, name in _PREFERENCE.items()}),
        alerts=[AlertOut.model_validate(a, from_attributes=True) for a in alerts.active(db, user)],
    )


@router.get("", response_model=NotificationsOut)
def notifications(db: Db, user: Me):
    return _status(db, user)


@router.post("/subscribe", response_model=NotificationsOut)
def subscribe(body: SubscriptionIn, db: Db, user: Me):
    if not webpush.allowed_endpoint(body.endpoint):
        raise HTTPException(400, "This browser's notification service isn't supported. Try Chrome, Edge, Firefox or Safari.")
    if not webpush.valid_keys(body.keys.p256dh, body.keys.auth):
        raise HTTPException(400, "The browser sent unusable notification keys.")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        sub = PushSubscription(endpoint=body.endpoint)
        db.add(sub)
    sub.user_id = user.id  # a browser belongs to whoever turned notifications on in it last
    sub.p256dh, sub.auth = body.keys.p256dh, body.keys.auth
    sub.label = body.label.strip()
    sub.last_error = None
    db.commit()
    return _status(db, user)


@router.post("/unsubscribe", response_model=NotificationsOut)
def unsubscribe(body: EndpointIn, db: Db, user: Me):
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id,
                                              PushSubscription.endpoint == body.endpoint))
    db.commit()
    return _status(db, user)


@router.delete("/devices/{device_id}", response_model=NotificationsOut)
def remove_device(device_id: int, db: Db, user: Me):
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id, PushSubscription.id == device_id))
    db.commit()
    return _status(db, user)


@router.post("/test")
def send_test(body: EndpointIn, db: Db, user: Me):
    """A test notification to this device (by its endpoint), or to every device when none is given."""
    limiter.check(f"push-test:{user.id}", 10, 3600)
    only = None
    if body.endpoint:
        only = db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == user.id,
                                                           PushSubscription.endpoint == body.endpoint))
        if only is None:
            raise HTTPException(400, "Notifications aren't on for this device.")
    elif not db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == user.id).limit(1)):
        raise HTTPException(400, "No device has notifications on.")
    message = {"title": "Job Tracker", "body": "Notifications work. New strong matches will show up like this.",
               "url": "/discover", "tag": "test"}
    return send_to_user(db, user, message, only_id=only)


@router.put("/settings", response_model=NotificationsOut)
def save_settings(body: NotifySettings, db: Db, user: Me):
    """Which notifications you get, when the morning summary comes, and when to suggest "ghosted"."""
    prefs = preferences_of(db, user).model_copy(update={name: getattr(body, f) for f, name in _PREFERENCE.items()})
    get_user_settings(db, user).preferences = prefs.model_dump()
    db.commit()
    return _status(db, user)


@router.post("/alerts/{alert_id}/dismiss", response_model=NotificationsOut)
def dismiss_alert(alert_id: int, db: Db, user: Me):
    """Close an alert by hand (it reopens if the problem is still there at the next check)."""
    a = owned(db, user, Alert, alert_id)
    if a.resolved_at is None:
        a.resolved_at = utcnow()
        db.commit()
    return _status(db, user)


@router.get("/alerts", response_model=list[AlertOut])
def open_alerts(db: Db, user: Me):
    """The open alerts, for the sidebar's Settings badge."""
    return [AlertOut.model_validate(a, from_attributes=True) for a in alerts.active(db, user)]
