"""Your calendar feed: interview rounds, deadlines and follow-ups, as events a phone or Google Calendar subscribes to."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import pipeline
from ..clock import utcnow
from ..models import Application, Outcome, Round, RoundType, Status, User
from . import ical

OVER = pipeline.CLOSED | {Status.offer}  # nothing left to do there, as on the Upcoming page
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


def feed(db: Session, user: User, origin: str) -> str:
    """The .ics file, with links back to Job Tracker at `origin`."""
    return ical.calendar(_rounds(db, user, origin) + _days(db, user, origin), "Job Tracker",
                         "Interview rounds, deadlines and follow-ups from Job Tracker", user.calendar_tz)


def _rounds(db: Session, user: User, origin: str) -> list[ical.Event]:
    here = ZoneInfo(user.calendar_tz) if user.calendar_tz else None
    rows = db.execute(
        select(Round, Application).join(Application, Round.application_id == Application.id)
        .where(Application.user_id == user.id, Round.scheduled_at >= utcnow() - HISTORY,
               # What's past or decided stays, as history. A round to come goes once the application is over.
               or_(Round.scheduled_at < datetime.now(), Round.outcome != Outcome.pending, pipeline.STILL_ON))
        .order_by(Round.scheduled_at, Round.id)
    ).all()
    events = []
    for r, a in rows:
        if r.scheduled_at is None:  # the query asks for dated rounds only
            continue
        # Rounds are entered as clock times where you are: placed exactly with your time zone, else shown as entered.
        start = r.scheduled_at.replace(tzinfo=here).astimezone(UTC) if here else r.scheduled_at
        done = "" if r.outcome == Outcome.pending else f" ({r.outcome.value})"
        events.append(ical.Event(
            uid=f"round-{r.id}@job-tracker",
            summary=f"{a.company} — {r.title or ROUND_NAMES.get(r.round_type, 'Interview')}{done}",
            start=start,
            end=start + timedelta(hours=1),
            description=_lines(a.role, r.title and ROUND_NAMES.get(r.round_type), _open(origin, a.id)),
            url=f"{origin}/applications/{a.id}",
            alarm_minutes=60 if r.outcome == Outcome.pending else None,
        ))
    return events


def _days(db: Session, user: User, origin: str) -> list[ical.Event]:
    """Deadlines and follow-ups, as all-day events."""
    since = (utcnow() - HISTORY).date()
    events = []
    for a in db.scalars(
        select(Application).where(Application.user_id == user.id, Application.status.not_in(OVER)).order_by(Application.id)
    ).all():
        for kind, day, label in (("deadline", a.deadline, "Deadline"), ("follow-up", a.follow_up_on, "Follow up")):
            if day is None or day < since:
                continue
            events.append(ical.Event(
                uid=f"{kind}-{a.id}@job-tracker",
                summary=f"{label}: {a.company} — {a.role}",
                start=day,
                end=day + timedelta(days=1),
                description=_open(origin, a.id),
                url=f"{origin}/applications/{a.id}",
            ))
    return events


def _open(origin: str, app_id: int) -> str:
    return f"Open in Job Tracker: {origin}/applications/{app_id}"


def _lines(*parts: str | None) -> str:
    return "\n".join(p for p in parts if p)
