"""Interview rounds, deadlines and follow-ups as a calendar your phone or Google Calendar can subscribe to.

The feed lives at a secret address (/api/calendar/<token>.ics), since calendar apps can't sign in. Turning it off or
resetting the address stops the old one from working.
"""

from __future__ import annotations

import re
import secrets
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..db import get_db
from ..models import Application, Outcome, Round, RoundType, Status, User
from ..public_link import link, public_origin
from ..security import get_current_user
from ..services import ical

router = APIRouter(prefix="/api/calendar", tags=["calendar"])

_TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}")
_TZ = re.compile(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){0,2}")
CLOSED = {Status.rejected, Status.withdrawn, Status.ghosted, Status.offer}  # as on the Upcoming page
HISTORY = timedelta(days=60)  # past events kept in the calendar
ROUND_NAMES = {
    RoundType.oa: "Online assessment",
    RoundType.dsa: "DSA round",
    RoundType.cs_fundamentals: "CS fundamentals round",
    RoundType.system_design: "System design round",
    RoundType.project_deep_dive: "Project deep-dive",
    RoundType.ml_theory: "ML theory round",
    RoundType.behavioral: "Behavioral round",
    RoundType.hr: "HR round",
    RoundType.managerial: "Managerial round",
    RoundType.other: "Interview",
}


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
    text = ical.calendar(events_for(db, user, origin), "Job Tracker",
                         "Interview rounds, deadlines and follow-ups from Job Tracker", user.calendar_tz)
    return Response(text, media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": 'inline; filename="job-tracker.ics"'})


@lru_cache(maxsize=16)
def _zone(name: str | None) -> ZoneInfo | None:
    """The time zone dates were entered in; None (times stay as entered) if this computer lacks time zone data."""
    try:
        return ZoneInfo(name) if name else None
    except (KeyError, ValueError, OSError):
        return None


def events_for(db: Session, user: User, origin: str, now: datetime | None = None) -> list[ical.Event]:
    now = now or utcnow()
    zone = _zone(user.calendar_tz)
    since = now - HISTORY
    events: list[ical.Event] = []
    rounds = db.execute(
        select(Round, Application).join(Application, Round.application_id == Application.id)
        .where(Application.user_id == user.id, Round.scheduled_at.is_not(None), Round.scheduled_at >= since)
        .order_by(Round.scheduled_at, Round.id)
    ).all()
    for r, a in rounds:
        if r.scheduled_at is None:  # the query asks for dated rounds only
            continue
        # Rounds are entered as clock times where you are; with your time zone they're placed exactly.
        start = r.scheduled_at.replace(tzinfo=zone).astimezone(UTC) if zone else r.scheduled_at
        name = r.title or ROUND_NAMES.get(r.round_type, "Interview")
        done = "" if r.outcome == Outcome.pending else f" ({r.outcome.value})"
        events.append(ical.Event(
            uid=f"round-{r.id}@job-tracker",
            summary=f"{a.company} — {name}{done}",
            start=start,
            end=start + timedelta(hours=1),
            description=_lines(a.role, r.title and ROUND_NAMES.get(r.round_type), _open(origin, a.id)),
            url=f"{origin}/applications/{a.id}",
            alarm_minutes=60 if r.outcome == Outcome.pending else None,
        ))
    apps = db.scalars(
        select(Application).where(Application.user_id == user.id, Application.status.not_in(CLOSED)).order_by(Application.id)
    ).all()
    for a in apps:
        for kind, day, label in (("deadline", a.deadline, "Deadline"), ("follow-up", a.follow_up_on, "Follow up")):
            if day is None or day < since.date():
                continue
            events.append(ical.Event(
                uid=f"{kind}-{a.id}@job-tracker",
                summary=f"{label}: {a.company} — {a.role}",
                start=day,
                end=day + timedelta(days=1),
                description=_lines(_open(origin, a.id)),
                url=f"{origin}/applications/{a.id}",
            ))
    return events


def _open(origin: str, app_id: int) -> str:
    return f"Open in Job Tracker: {origin}/applications/{app_id}"


def _lines(*parts: str | None) -> str:
    return "\n".join(p for p in parts if p)
