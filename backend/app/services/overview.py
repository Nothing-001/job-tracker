"""The few numbers around the pages, each page's in one small answer: beside the menu, above the board, at the top of
Discover. The website asks for them with every page you open, often over the phone link, so they're counted here instead
of sending it whole lists to count."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import get_settings
from ..llm import LLM
from ..models import Application, EmailMessage, GmailAccount, Outcome, Round, User
from ..owner import ai_status
from ..user_settings import get_user_settings, preferences_of
from . import alerts, listing, outreach
from .discovery import CHECKS
from .fetching import plan_sources

# Emails about an application of yours; the rest are job alerts, recruiters and other mail.
ABOUT_YOURS = ("application_received", "oa_invite", "interview_invite", "offer", "rejection")


def strong_matches(db: Session, user: User) -> int:
    """How many jobs on Discover's New tab reach your minimum score."""
    prefs = preferences_of(db, user)
    return sum(score >= prefs.min_score for _, score in listing.on_tab(db, user, prefs).rows)


def sidebar(db: Session, user: User, llm: LLM) -> dict:
    ready, detail = ai_status(db, user, llm)
    return {
        "jobs": strong_matches(db, user),
        "outreach": len(outreach.suggestions(db, user)),
        "alerts": len(alerts.active(db, user)),
        "ai_ready": ready,
        "ai_detail": detail,
        "gmail_configured": get_settings().gmail_configured,
        "inboxes": list(db.scalars(select(GmailAccount).where(GmailAccount.user_id == user.id).order_by(GmailAccount.id))),
    }


def board(db: Session, user: User) -> dict:
    updates = db.scalar(select(func.count()).select_from(EmailMessage).where(
        EmailMessage.user_id == user.id, EmailMessage.category.in_(ABOUT_YOURS),
        EmailMessage.received_at > utcnow() - timedelta(days=7)))
    upcoming = db.execute(
        select(Round, Application.company).join(Application)
        .where(Application.user_id == user.id, Round.outcome == Outcome.pending,
               Round.scheduled_at > datetime.now() - timedelta(hours=1))  # as you typed it: this computer's own time
        .order_by(Round.scheduled_at, Round.id).limit(1)
    ).first()
    return {"matches": strong_matches(db, user), "updates": updates or 0, "next": upcoming and {
        "application_id": upcoming.Round.application_id, "company": upcoming.company, "title": upcoming.Round.title,
        "round_type": upcoming.Round.round_type, "scheduled_at": upcoming.Round.scheduled_at,
    }}


def discover(db: Session, user: User, llm: LLM) -> dict:
    prefs = preferences_of(db, user)
    return {
        "planned": len(plan_sources(prefs)),
        "last_checked": get_user_settings(db, user).discovery_ran_at,
        "checking": CHECKS.running(user.id),
        "ai": ai_status(db, user, llm)[0],
        "ai_per_run": prefs.ai_per_run,
        "google": bool(get_settings().jsearch_api_key),  # Check on Google, in a job's details
        "min_score": prefs.min_score,
    }
