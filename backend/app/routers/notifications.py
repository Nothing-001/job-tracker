"""Notifications: turning them on or off per device, a test, which kinds you get, and the open alerts."""

from __future__ import annotations

from datetime import datetime

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Alert, PushSubscription, User, utcnow
from ..ratelimit import limiter
from ..security import get_current_user
from ..services import alerts, webpush
from ..services.notify import send_to_user
from ..user_settings import get_user_settings, preferences_of, valid_zone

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
    time_zone: str = Field(default="", max_length=64)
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


def _settings(db: Session, user: User) -> NotifySettings:
    p = preferences_of(db, user)
    return NotifySettings(matches=p.notify_matches, alerts=p.notify_alerts, digest=p.notify_digest,
                          alert_setup=p.notify_alert_setup, digest_hour=p.digest_hour, time_zone=p.time_zone, ghost_after_days=p.ghost_after_days)


def _status(db: Session, user: User) -> NotificationsOut:
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id).order_by(PushSubscription.id))
    return NotificationsOut(
        public_key=webpush.public_key(),
        devices=[DeviceOut.model_validate(s, from_attributes=True) for s in subs],
        settings=_settings(db, user),
        alerts=[AlertOut.model_validate(a, from_attributes=True) for a in alerts.active(db, user)],
    )


def _valid_keys(keys: KeysIn) -> bool:
    try:
        point, secret = webpush.b64d(keys.p256dh), webpush.b64d(keys.auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
    except (ValueError, TypeError):
        return False
    return len(point) == 65 and len(secret) == 16


@router.get("", response_model=NotificationsOut)
def notifications(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return _status(db, user)


@router.post("/subscribe", response_model=NotificationsOut)
def subscribe(body: SubscriptionIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if not webpush.allowed_endpoint(body.endpoint):
        raise HTTPException(400, "This browser's notification service isn't supported. Try Chrome, Edge, Firefox or Safari.")
    if not _valid_keys(body.keys):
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
def unsubscribe(body: EndpointIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id,
                                              PushSubscription.endpoint == body.endpoint))
    db.commit()
    return _status(db, user)


@router.delete("/devices/{device_id}", response_model=NotificationsOut)
def remove_device(device_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id, PushSubscription.id == device_id))
    db.commit()
    return _status(db, user)


@router.post("/test")
def send_test(body: EndpointIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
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
def save_settings(body: NotifySettings, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Which notifications you get, when the morning summary comes, and when to suggest "ghosted"."""
    if body.time_zone and not valid_zone(body.time_zone):
        raise HTTPException(422, f"Unknown time zone: {body.time_zone}")
    prefs = preferences_of(db, user).model_copy(update={
        "notify_matches": body.matches, "notify_alerts": body.alerts, "notify_digest": body.digest,
        "notify_alert_setup": body.alert_setup,
        "digest_hour": body.digest_hour, "time_zone": body.time_zone.strip(), "ghost_after_days": body.ghost_after_days,
    })
    get_user_settings(db, user).preferences = prefs.model_dump()
    db.commit()
    return _status(db, user)


@router.post("/alerts/{alert_id}/dismiss", response_model=NotificationsOut)
def dismiss_alert(alert_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Close an alert by hand (it reopens if the problem is still there at the next check)."""
    a = db.get(Alert, alert_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(404, "Alert not found")
    if a.resolved_at is None:
        a.resolved_at = utcnow()
        db.commit()
    return _status(db, user)


@router.get("/alerts", response_model=list[AlertOut])
def open_alerts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """The open alerts, for the sidebar's Settings badge."""
    return [AlertOut.model_validate(a, from_attributes=True) for a in alerts.active(db, user)]
