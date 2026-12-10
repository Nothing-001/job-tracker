"""Turning notifications on or off for a device, and sending it a test."""

from __future__ import annotations

from datetime import datetime

from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import PushSubscription, User
from ..ratelimit import limiter
from ..security import get_current_user
from ..services import webpush
from ..services.notify import send_to_user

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


class NotificationsOut(BaseModel):
    public_key: str  # the browser subscribes with this
    devices: list[DeviceOut]


def _status(db: Session, user: User) -> NotificationsOut:
    subs = db.scalars(select(PushSubscription).where(PushSubscription.user_id == user.id).order_by(PushSubscription.id))
    return NotificationsOut(public_key=webpush.public_key(), devices=[DeviceOut.model_validate(s, from_attributes=True)
                                                                     for s in subs])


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
