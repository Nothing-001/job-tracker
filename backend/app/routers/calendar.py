"""Interview rounds, deadlines and follow-ups as a calendar your phone or Google Calendar can subscribe to.

The feed lives at a secret address (/api/calendar/<token>.ics), since calendar apps can't sign in. Turning it off or
resetting the address stops the old one from working.
"""

from __future__ import annotations

import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import User
from ..public_link import link, public_origin
from ..security import get_current_user
from ..services import calendar_feed

router = APIRouter(prefix="/api/calendar", tags=["calendar"])

_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}")
_TZ = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){0,2}")


class CalendarOut(BaseModel):
    enabled: bool
    path: str | None = None  # the feed's address on this server
    public_origin: str | None = None  # the public link (https://….ts.net) while it's on
    private_origin: str | None = None  # the same address while only your Tailscale devices can reach it
    tz: str | None = None


class CalendarIn(BaseModel):
    tz: str = Field(default="", max_length=64)  # the browser's time zone, e.g. Asia/Kolkata


def _out(user: User) -> CalendarOut:
    origin, mode = link()
    links = {"public_origin": origin if mode == "public" else None, "private_origin": origin if mode == "private" else None}
    if not user.calendar_token:
        return CalendarOut(enabled=False, **links)
    return CalendarOut(enabled=True, path=f"/api/calendar/{user.calendar_token}.ics", tz=user.calendar_tz, **links)


@router.get("", response_model=CalendarOut)
def calendar_info(user: User = Depends(get_current_user)):
    return _out(user)


@router.post("", response_model=CalendarOut)
def calendar_on(body: CalendarIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Turn the feed on, or give it a new address (the old one stops working)."""
    user.calendar_token = secrets.token_urlsafe(24)
    user.calendar_tz = body.tz if _TZ.fullmatch(body.tz) else None
    db.commit()
    return _out(user)


@router.delete("", response_model=CalendarOut)
def calendar_off(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    user.calendar_token = None
    db.commit()
    return _out(user)


@router.get("/{token}.ics", include_in_schema=False)
def feed(token: str, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.calendar_token == token)) if _TOKEN.fullmatch(token) else None
    if user is None:
        raise HTTPException(404, "Not found")
    origin = public_origin() or str(request.base_url).rstrip("/")
    text = calendar_feed.feed(db, user, origin)
    return Response(text, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="job-tracker.ics"'})
