"""Emails you write from the app: writing one with the AI, sending it through Gmail, and who's worth writing to next.
An email leaves only through `send`, and only the Send button calls that.

A draft's states: draft → sending → sent, or failed (which can be edited and sent again). "sending" is a claim taken
in one database step before Gmail is asked, so a second Send of the same draft (a double tap, another tab, a retried
request) finds it taken and sends nothing. Sent and sending drafts can't be edited or deleted.
"""

import base64
from datetime import datetime, timedelta
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr

from sqlalchemy import ColumnElement, CursorResult, func, select, update
from sqlalchemy.orm import InstrumentedAttribute, Session

from .. import ai_models as M
from .. import prompts as P
from ..clock import utcnow
from ..config import get_settings
from ..errors import Conflict, Invalid, LimitReached, NoAnswer
from ..llm import LLM
from ..models import (
    Application,
    Contact,
    EmailMessage,
    GmailAccount,
    OutboundEmail,
    Outcome,
    Round,
    RoundType,
    Status,
    User,
)
from ..pipeline import log_event
from ..schemas import Suggestion
from ..textutil import norm_company
from ..user_settings import profile_of
from .claims import only_true
from .gmail import Gmail, GmailError

SENDABLE = ("draft", "failed")
LOCKED = {"sent": "This email was already sent.", "sending": "This email is being sent right now."}
INTERRUPTED = "The app stopped while sending this. Check your Gmail Sent folder before sending it again."
BROKE = "Sending failed unexpectedly. Check your Gmail Sent folder before trying again."


# ------------------------------------------------------------------ writing
def write(db: Session, user: User, llm: LLM, kind: str, instructions: str | None, to_name: str | None,
          contact: Contact | None, app: Application | None, original: EmailMessage | None) -> M.OutreachOut:
    """A subject and a body by the AI, from your profile and whatever the draft is about."""
    prof = profile_of(db, user)
    sender = {
        "name": f"{prof.first_name} {prof.last_name}".strip() or user.name,
        "college": prof.college, "degree": prof.degree, "graduation_year": prof.graduation_year,
        "phone": prof.phone, "linkedin": prof.linkedin_url,
    }
    about = {
        "to_name": to_name, "to_title": contact.title if contact else None, "relation": contact.relation if contact else None,
        "company": (app.company if app else None) or (contact.company if contact else None) or (original.company if original else None),
        "role": app.role if app else None,
        "application_status": app.status.value if app else None,
        "applied_on": app.applied_on.isoformat() if app and app.applied_on else None,
        "job_description_excerpt": (app.jd_text or "")[:1500] if app else None,
        "email_being_replied_to": f"Subject: {original.subject}\n{original.snippet}" if original else None,
    }
    draft = llm.ask(P.BASE_SYSTEM, P.outreach_prompt(kind, sender, about, instructions), M.OutreachOut, "outreach")
    told = "\n".join(f"{k}: {v}" for k, v in {**sender, "asked for": instructions}.items() if v)
    draft.body, _ = only_true(llm, draft.by, draft.body, P.block("sender", told), "\n".join(f"{k}: {v}" for k, v in about.items() if v))
    return draft


def reply_subject(original: EmailMessage) -> str:
    return original.subject if original.subject.lower().startswith("re:") else f"Re: {original.subject}"


def default_account(db: Session, user: User) -> GmailAccount | None:
    """The inbox your emails leave from unless you pick another."""
    return db.scalar(select(GmailAccount).where(GmailAccount.user_id == user.id)
                     .order_by(GmailAccount.is_default_sender.desc(), GmailAccount.id))


# ------------------------------------------------------------------ sending
def _rows(result: object) -> int:
    """How many rows an UPDATE changed (Session.execute returns a CursorResult for one)."""
    assert isinstance(result, CursorResult)
    return result.rowcount


def require_editable(d: OutboundEmail) -> None:
    if d.status in LOCKED:
        raise Conflict(LOCKED[d.status])


def _claim(db: Session, d: OutboundEmail) -> str:
    """Take the draft for sending, or refuse if it's already sent or being sent. Returns the state it had."""
    before = d.status
    claim = update(OutboundEmail).where(OutboundEmail.id == d.id, OutboundEmail.status.in_(SENDABLE))
    taken = _rows(db.execute(claim.values(status="sending").execution_options(synchronize_session=False)))
    db.commit()
    db.refresh(d)
    if not taken:
        raise Conflict(LOCKED.get(d.status, "This email can't be sent right now."))
    return before


def _check_daily_limit(db: Session, user: User, d: OutboundEmail) -> None:
    """Counted with the claim held: emails sent in the last day plus others being sent now, so two Sends at once
    can't both slip under the limit."""
    others = db.scalar(select(func.count(OutboundEmail.id)).where(
        OutboundEmail.user_id == user.id, OutboundEmail.id != d.id,
        ((OutboundEmail.status == "sent") & (OutboundEmail.sent_at >= utcnow() - timedelta(days=1)))
        | (OutboundEmail.status == "sending"),
    )) or 0
    limit = get_settings().outreach_daily_limit
    if others >= limit:
        raise LimitReached(f"Daily limit reached ({limit} emails in 24 hours). This protects your inbox's reputation.")


def _message(from_email: str, from_name: str, d: OutboundEmail, in_reply_to: str | None) -> str:
    """The email as Gmail takes it: a complete message, base64 for a web address."""
    msg = MimeMessage()
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = formataddr((d.to_name or "", d.to_email))
    msg["Subject"] = d.subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(d.body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()


def send(db: Session, user: User, d: OutboundEmail, account: GmailAccount | None) -> None:
    """Send one draft from `account`, once. A Problem says why when it can't be sent."""
    require_editable(d)
    if account is None:
        raise Invalid("Connect a Gmail account first (Settings → Gmail).")
    if account.status == "reauth":
        raise Invalid(f"{account.email} needs to be reconnected before it can send.")
    before = _claim(db, d)
    try:
        _check_daily_limit(db, user, d)
    except LimitReached:
        d.status = before
        db.commit()
        raise
    try:
        original = db.get(EmailMessage, d.reply_to_email_id) if d.reply_to_email_id else None
        in_reply_to = (original.details or {}).get("message_id") if original else None
        raw = _message(account.email, user.name, d, in_reply_to)
        sent = Gmail(account).send(raw, thread_id=original.thread_id if original else None)
    except GmailError as e:
        d.status, d.error = "failed", str(e)[:500]
        db.commit()
        raise NoAnswer(f"Gmail didn't send it: {e}") from e
    except Exception:
        db.rollback()
        d.status, d.error = "failed", BROKE
        db.commit()
        raise
    d.status, d.sent_at, d.error = "sent", utcnow(), None
    d.gmail_message_id, d.gmail_thread_id = sent.get("id"), sent.get("threadId")
    d.account_id = account.id
    _note_it_was_sent(db, d)
    db.commit()


def _note_it_was_sent(db: Session, d: OutboundEmail) -> None:
    """On the contact ("last contacted") and in the application's timeline."""
    contact = db.get(Contact, d.contact_id) if d.contact_id else None
    if contact:
        contact.last_contacted_at = d.sent_at
    app = db.get(Application, d.application_id) if d.application_id else None
    if app:
        log_event(app, "email", f"Emailed {d.to_name or d.to_email}: {d.subject[:150]}")


def recover_interrupted_sends(db: Session) -> int:
    """At start: a send the app was in the middle of when it stopped is shown as failed, with a note to check Gmail
    first (it may or may not have gone out). Only one Job Tracker runs, so any "sending" left is such a one."""
    n = _rows(db.execute(update(OutboundEmail).where(OutboundEmail.status == "sending")
                         .values(status="failed", error=INTERRUPTED)))
    db.commit()
    return n


# ------------------------------------------------------------------ who to write to
def suggestions(db: Session, user: User) -> list[Suggestion]:
    """A follow-up where nobody answered for 10 days, and a thank-you after an interview in the last 2 days."""
    now = utcnow()
    wrote = _latest(db, OutboundEmail.application_id, OutboundEmail.created_at, OutboundEmail.user_id == user.id)
    heard = _latest(db, EmailMessage.application_id, EmailMessage.received_at, EmailMessage.user_id == user.id)
    thanked = _latest(db, OutboundEmail.application_id, OutboundEmail.created_at, OutboundEmail.user_id == user.id,
                      OutboundEmail.kind == "thank_you", OutboundEmail.created_at >= now - timedelta(days=3))
    met = {r.application_id: r for r in db.scalars(
        select(Round).join(Application).where(
            Application.user_id == user.id, Round.scheduled_at <= now, Round.scheduled_at >= now - timedelta(days=2),
            Round.round_type != RoundType.oa,
        ).order_by(Round.scheduled_at))}  # the last one of each application stays
    known = {company: c for c in db.scalars(select(Contact).where(Contact.user_id == user.id).order_by(Contact.id.desc()))
             if (company := norm_company(c.company))}
    out: list[Suggestion] = []
    for a in db.scalars(select(Application).where(Application.user_id == user.id).order_by(Application.id)):
        reasons = {}
        quiet_since = max(wrote.get(a.id, datetime.min), heard.get(a.id, datetime.min))
        if a.status == Status.applied and a.applied_on and (now - quiet_since).days >= 10:
            days = (now.date() - a.applied_on).days
            if days >= 10:
                reasons["follow_up"] = f"Applied {days} days ago with no reply yet."
        r = met.get(a.id)
        if r and r.outcome != Outcome.failed and a.id not in thanked:
            reasons["thank_you"] = f"Interview on {r.scheduled_at:%d %b}. A short thank-you helps."
        contact = known.get(norm_company(a.company))
        out += [Suggestion(kind=kind, application_id=a.id, company=a.company, role=a.role, reason=reason,
                           contact_id=contact.id if contact else None, contact_name=contact.name if contact else None)
                for kind, reason in reasons.items()]
    return out


def _latest(db: Session, application: InstrumentedAttribute, when: InstrumentedAttribute,
            *which: ColumnElement[bool]) -> dict[int, datetime]:
    """Each application's newest of something."""
    rows = db.execute(select(application, func.max(when)).where(application.is_not(None), *which).group_by(application))
    return {app_id: at for app_id, at in rows}
