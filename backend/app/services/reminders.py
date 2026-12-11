"""Reminders: the morning summary on your phone, and applications that have gone quiet.

The morning summary goes out once a day at your chosen hour (8:00 unless changed) when there's something to say:
interviews and assessments scheduled today, deadlines today or tomorrow, follow-ups that are due, and how many
applications look ghosted. A day with none of these sends nothing.

"Looks ghosted": an application still at Applied, Online assessment or Interviewing with no news (no status
change, email or round) for `ghost_after_days` days (28 unless changed). It's only ever a suggestion: you mark
it ghosted, or press "Not yet" to be asked again in two weeks.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..models import Application, Outcome, Round, Status, User, UserSettings
from ..user_settings import Preferences

WAITING = (Status.applied, Status.oa, Status.interviewing)
OPEN = (Status.wishlist, Status.applied, Status.oa, Status.interviewing)
NEWS = ("status", "email", "round")  # timeline entries that count as hearing something
SNOOZE_DAYS = 14
LATEST_HOUR = 20  # a summary not sent by then (the laptop was off) waits for tomorrow


@dataclass
class Quiet:
    app: Application
    last_news: date
    days: int


def last_news(app: Application) -> date:
    """The last day something happened on this application: applied, a status change, an email, a past round."""
    days = [app.created_at.date()]
    if app.applied_on:
        days.append(app.applied_on)
    days += [e.created_at.date() for e in app.events if e.kind in NEWS]
    days += [r.scheduled_at.date() for r in app.rounds if r.scheduled_at and r.scheduled_at.date() <= date.today()]
    return max(days)


def quiet_applications(db: Session, user: User, prefs: Preferences, today: date | None = None) -> list[Quiet]:
    """Applications waiting on the employer with no news for ghost_after_days, quietest first."""
    if prefs.ghost_after_days <= 0:
        return []
    today = today or date.today()
    apps = db.scalars(
        select(Application)
        .where(Application.user_id == user.id, Application.status.in_(WAITING))
        .options(selectinload(Application.events), selectinload(Application.rounds))
    ).all()
    out = []
    for a in apps:
        if a.ghost_snooze_until and a.ghost_snooze_until > today:
            continue
        news = last_news(a)
        days = (today - news).days
        if days >= prefs.ghost_after_days:
            out.append(Quiet(a, news, days))
    return sorted(out, key=lambda q: -q.days)


def summary(db: Session, user: User, prefs: Preferences, today: date) -> dict | None:
    """The morning summary for `today` as a notification, or None when there's nothing to say."""
    start, end = datetime.combine(today, time.min), datetime.combine(today + timedelta(days=1), time.min)
    rounds = db.execute(
        select(Round, Application).join(Application, Round.application_id == Application.id)
        .where(Application.user_id == user.id, Round.scheduled_at >= start, Round.scheduled_at < end,
               Round.outcome == Outcome.pending)
        .order_by(Round.scheduled_at)
    ).all()
    open_apps = db.scalars(select(Application).where(Application.user_id == user.id, Application.status.in_(OPEN))).all()
    deadlines = sorted((a for a in open_apps if a.deadline and today <= a.deadline <= today + timedelta(days=1)),
                       key=lambda a: a.deadline or today)
    follow_ups = sorted((a for a in open_apps if a.follow_up_on and a.follow_up_on <= today),
                        key=lambda a: a.follow_up_on or today)
    quiet = quiet_applications(db, user, prefs, today)
    if not (rounds or deadlines or follow_ups or quiet):
        return None

    lines, counts = [], []
    for r, a in rounds:
        lines.append(f"{r.scheduled_at:%H:%M} {a.company} — {r.title or 'Interview'}")
    if rounds:
        counts.append(f"{len(rounds)} round{'s' if len(rounds) > 1 else ''}")
    for a in deadlines:
        lines.append(f"Deadline {'today' if a.deadline == today else 'tomorrow'}: {a.company} — {a.role}")
    if deadlines:
        counts.append(f"{len(deadlines)} deadline{'s' if len(deadlines) > 1 else ''}")
    for a in follow_ups:
        lines.append(f"Follow up: {a.company} — {a.role}")
    if follow_ups:
        counts.append(f"{len(follow_ups)} follow-up{'s' if len(follow_ups) > 1 else ''}")
    if quiet:
        lines.append(f"{len(quiet)} application{'s' if len(quiet) > 1 else ''} with no reply for "
                     f"{prefs.ghost_after_days}+ days")
        counts.append(f"{len(quiet)} quiet")
    shown = lines[:5] + ([f"and {len(lines) - 5} more"] if len(lines) > 5 else [])
    return {"title": "Today: " + ", ".join(counts), "body": "\n".join(shown),
            "url": "/upcoming" if (rounds or deadlines or follow_ups) else "/", "tag": "digest"}


def summary_due(us: UserSettings, prefs: Preferences, now_local: datetime) -> bool:
    return (prefs.notify_digest and prefs.digest_hour <= now_local.hour < max(LATEST_HOUR, prefs.digest_hour + 1)
            and us.digest_sent_on != now_local.date())
