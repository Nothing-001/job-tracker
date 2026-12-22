"""Contacts and outgoing email. Drafts are only ever sent by an explicit POST .../send from the user."""

import base64
import re
from datetime import datetime, timedelta
from email.message import EmailMessage as MimeMessage
from email.utils import formataddr

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import CursorResult, func, select, update
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..config import get_settings
from ..db import get_db
from ..llm import LLM, get_llm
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
    utcnow,
)
from ..pipeline import log_event
from ..schemas import http_url
from ..security import get_current_user
from ..services.gmail import Gmail, GmailAuthError, GmailError
from ..textutil import norm_company
from ..user_settings import profile_of
from .ai import call_llm, require_ai_access

router = APIRouter(prefix="/api", tags=["outreach"])

_CRLF = re.compile(r"[\r\n]")


def _no_newlines(v: str | None) -> str | None:
    if v is not None and _CRLF.search(v):
        raise ValueError("can't contain line breaks")
    return v


# ------------------------------------------------------------------ contacts
class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    company: str | None = Field(default=None, max_length=200)
    title: str | None = Field(default=None, max_length=200)
    relation: str = Field(default="other", pattern="^(recruiter|referral|alumni|hiring_manager|other)$")
    linkedin_url: str | None = None
    notes: str | None = Field(default=None, max_length=4000)

    _nl = field_validator("name", "company", "title")(classmethod(lambda cls, v: _no_newlines(v)))

    @field_validator("linkedin_url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return http_url(v)


class ContactOut(BaseModel):
    """A contact as stored, without ContactIn's checks: one saved from an email can break them (an odd address, a line
    break in the name), and would take the whole list down with it."""

    id: int
    name: str
    email: str
    company: str | None
    title: str | None
    relation: str
    linkedin_url: str | None
    notes: str | None
    source: str
    last_contacted_at: datetime | None
    created_at: datetime


def _owned_contact(db: Session, user: User, cid: int) -> Contact:
    c = db.get(Contact, cid)
    if c is None or c.user_id != user.id:
        raise HTTPException(404, "Contact not found")
    return c


def _check_email_free(db: Session, user: User, email: str, contact_id: int | None = None) -> None:
    """One contact per address. contact_id: the contact being edited, which may keep its own."""
    have = db.scalar(select(Contact.id).where(Contact.user_id == user.id, Contact.email == email))
    if have is not None and have != contact_id:
        raise HTTPException(409, "You already have a contact with this email")


@router.get("/contacts", response_model=list[ContactOut])
def list_contacts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.scalars(select(Contact).where(Contact.user_id == user.id).order_by(Contact.name)).all()


@router.post("/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(body: ContactIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    email = body.email.lower()
    _check_email_free(db, user, email)
    c = Contact(user_id=user.id, **{**body.model_dump(), "email": email})
    db.add(c)
    db.commit()
    return c


@router.put("/contacts/{cid}", response_model=ContactOut)
def update_contact(cid: int, body: ContactIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    c = _owned_contact(db, user, cid)
    email = body.email.lower()
    _check_email_free(db, user, email, c.id)
    for k, v in {**body.model_dump(), "email": email}.items():
        setattr(c, k, v)
    db.commit()
    return c


@router.delete("/contacts/{cid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(_owned_contact(db, user, cid))
    db.commit()


# ------------------------------------------------------------------ drafts
class DraftCreate(BaseModel):
    kind: str = Field(default="custom", pattern="^(follow_up|thank_you|referral_request|reply|custom)$")
    to_email: EmailStr | None = None
    to_name: str | None = Field(default=None, max_length=200)
    contact_id: int | None = None
    application_id: int | None = None
    reply_to_email_id: int | None = None
    account_id: int | None = None
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=20000)
    generate: bool = False
    instructions: str | None = Field(default=None, max_length=2000)

    _nl = field_validator("to_name", "subject")(classmethod(lambda cls, v: _no_newlines(v)))


class DraftUpdate(BaseModel):
    to_email: EmailStr | None = None
    to_name: str | None = Field(default=None, max_length=200)
    subject: str | None = Field(default=None, min_length=1, max_length=300)
    body: str | None = Field(default=None, min_length=1, max_length=20000)
    account_id: int | None = None

    _nl = field_validator("to_name", "subject")(classmethod(lambda cls, v: _no_newlines(v)))


class DraftOut(BaseModel):
    id: int
    kind: str
    status: str
    to_email: str
    to_name: str | None
    subject: str
    body: str
    account_id: int | None
    account_email: str | None
    contact_id: int | None
    application_id: int | None
    application_label: str | None
    reply_to_email_id: int | None
    error: str | None
    created_at: datetime
    sent_at: datetime | None


def _draft_out(db: Session, d: OutboundEmail) -> DraftOut:
    acct = db.get(GmailAccount, d.account_id) if d.account_id else None
    app = db.get(Application, d.application_id) if d.application_id else None
    return DraftOut(
        **{f: getattr(d, f) for f in DraftOut.model_fields if hasattr(d, f) and f not in ("account_email", "application_label")},
        account_email=acct.email if acct else None,
        application_label=f"{app.company} — {app.role}" if app else None,
    )


def _owned_draft(db: Session, user: User, did: int) -> OutboundEmail:
    d = db.get(OutboundEmail, did)
    if d is None or d.user_id != user.id:
        raise HTTPException(404, "Draft not found")
    return d


# ------------------------------------------------------------------ a draft's states
# draft → sending → sent, or failed (which can be edited and sent again). "sending" is a claim taken in one database
# step before Gmail is asked, so a second Send of the same draft (a double tap, another tab, a retried request)
# finds it taken and sends nothing. Sent and sending drafts can't be edited or deleted.
SENDABLE = ("draft", "failed")
LOCKED = {"sent": "This email was already sent.", "sending": "This email is being sent right now."}
INTERRUPTED = "The app stopped while sending this. Check your Gmail Sent folder before sending it again."


def _rows(result: object) -> int:
    """How many rows an UPDATE changed (Session.execute returns a CursorResult for one)."""
    assert isinstance(result, CursorResult)
    return result.rowcount


def _editable(d: OutboundEmail) -> None:
    if d.status in LOCKED:
        raise HTTPException(409, LOCKED[d.status])


def _claim(db: Session, d: OutboundEmail) -> str:
    """Take the draft for sending, or refuse if it's already sent or being sent. Returns the state it had."""
    before = d.status
    claim = update(OutboundEmail).where(OutboundEmail.id == d.id, OutboundEmail.status.in_(SENDABLE))
    taken = _rows(db.execute(claim.values(status="sending").execution_options(synchronize_session=False)))
    db.commit()
    db.refresh(d)
    if not taken:
        raise HTTPException(409, LOCKED.get(d.status, "This email can't be sent right now."))
    return before


def recover_interrupted_sends(db: Session) -> int:
    """At start: a send the app was in the middle of when it stopped is shown as failed, with a note to check Gmail
    first (it may or may not have gone out). Only one Job Tracker runs, so any "sending" left is such a one."""
    n = _rows(db.execute(update(OutboundEmail).where(OutboundEmail.status == "sending")
                         .values(status="failed", error=INTERRUPTED)))
    db.commit()
    return n


def _check_account(db: Session, user: User, account_id: int | None) -> GmailAccount | None:
    if account_id is None:
        return db.scalar(
            select(GmailAccount).where(GmailAccount.user_id == user.id).order_by(GmailAccount.is_default_sender.desc(), GmailAccount.id)
        )
    a = db.get(GmailAccount, account_id)
    if a is None or a.user_id != user.id:
        raise HTTPException(422, "account_id does not belong to you")
    return a


@router.get("/outreach/drafts", response_model=list[DraftOut])
def list_drafts(status_: str = Query("draft", alias="status"), db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    stmt = select(OutboundEmail).where(OutboundEmail.user_id == user.id)
    if status_ != "all":
        stmt = stmt.where(OutboundEmail.status == status_)
    return [_draft_out(db, d) for d in db.scalars(stmt.order_by(OutboundEmail.id.desc()).limit(300))]


@router.post("/outreach/drafts", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def create_draft(
    body: DraftCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user), llm: LLM = Depends(get_llm)
):
    contact = _owned_contact(db, user, body.contact_id) if body.contact_id else None
    app = None
    if body.application_id:
        app = db.get(Application, body.application_id)
        if app is None or app.user_id != user.id:
            raise HTTPException(422, "application_id does not belong to you")
    original = None
    if body.reply_to_email_id:
        original = db.get(EmailMessage, body.reply_to_email_id)
        if original is None or original.user_id != user.id:
            raise HTTPException(422, "reply_to_email_id does not belong to you")
    to_email = (body.to_email or (contact.email if contact else None) or (original.from_email if original else None))
    if not to_email:
        raise HTTPException(422, "Who is this to? Give an email address or pick a contact.")
    to_name = body.to_name or (contact.name if contact else None) or (original.from_name if original else None)
    account = _check_account(db, user, body.account_id)
    subject, text = body.subject, body.body
    if body.generate:
        llm = require_ai_access(db, user, llm)
        prof = profile_of(db, user)
        sender = {
            "name": f"{prof.first_name} {prof.last_name}".strip() or user.name,
            "college": prof.college, "degree": prof.degree, "graduation_year": prof.graduation_year,
            "phone": prof.phone, "linkedin": prof.linkedin_url,
        }
        ctx = {
            "to_name": to_name, "to_title": contact.title if contact else None, "relation": contact.relation if contact else None,
            "company": (app.company if app else None) or (contact.company if contact else None) or (original.company if original else None),
            "role": app.role if app else None,
            "application_status": app.status.value if app else None,
            "applied_on": app.applied_on.isoformat() if app and app.applied_on else None,
            "job_description_excerpt": (app.jd_text or "")[:1500] if app else None,
            "email_being_replied_to": f"Subject: {original.subject}\n{original.snippet}" if original else None,
        }
        out = call_llm(llm, P.BASE_SYSTEM, P.outreach_prompt(body.kind, sender, ctx, body.instructions), P.OUTREACH_SCHEMA, M.OutreachOut)
        subject = subject or out["subject"]
        text = out["body"]
    if original and not subject:
        subject = original.subject if original.subject.lower().startswith("re:") else f"Re: {original.subject}"
    if not subject or not text:
        raise HTTPException(422, "A draft needs a subject and a body (or set generate: true).")
    d = OutboundEmail(
        user_id=user.id, account_id=account.id if account else None, contact_id=contact.id if contact else None,
        application_id=app.id if app else None, reply_to_email_id=original.id if original else None,
        to_email=to_email.lower(), to_name=to_name, subject=_CRLF.sub(" ", subject)[:300], body=text, kind=body.kind,
    )
    db.add(d)
    db.commit()
    return _draft_out(db, d)


@router.patch("/outreach/drafts/{did}", response_model=DraftOut)
def update_draft(did: int, body: DraftUpdate, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = _owned_draft(db, user, did)
    _editable(d)
    changes = body.model_dump(exclude_unset=True)
    if "account_id" in changes:
        _check_account(db, user, changes["account_id"])
    for k, v in changes.items():
        if v is not None:
            setattr(d, k, v.lower() if k == "to_email" else v)
    d.status, d.error = "draft", None
    db.commit()
    return _draft_out(db, d)


@router.delete("/outreach/drafts/{did}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(did: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = _owned_draft(db, user, did)
    _editable(d)
    db.delete(d)
    db.commit()


def build_raw(from_email: str, from_name: str, d: OutboundEmail, in_reply_to: str | None) -> str:
    msg = MimeMessage()
    msg["From"] = formataddr((from_name, from_email))
    msg["To"] = formataddr((d.to_name or "", d.to_email))
    msg["Subject"] = d.subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(d.body)
    return base64.urlsafe_b64encode(msg.as_bytes()).decode()


@router.post("/outreach/drafts/{did}/send", response_model=DraftOut)
def send_draft(did: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = _owned_draft(db, user, did)
    _editable(d)
    account = _check_account(db, user, d.account_id)
    if account is None:
        raise HTTPException(422, "Connect a Gmail account first (Settings → Connections).")
    if account.status == "reauth":
        raise HTTPException(422, f"{account.email} needs to be reconnected before it can send.")
    before = _claim(db, d)
    # Counted with the claim held: emails sent in the last day plus others being sent now, so two Sends at once
    # can't both slip under the limit.
    others = db.scalar(select(func.count(OutboundEmail.id)).where(
        OutboundEmail.user_id == user.id, OutboundEmail.id != d.id,
        ((OutboundEmail.status == "sent") & (OutboundEmail.sent_at >= utcnow() - timedelta(days=1)))
        | (OutboundEmail.status == "sending"),
    )) or 0
    limit = get_settings().outreach_daily_limit
    if others >= limit:
        d.status = before
        db.commit()
        raise HTTPException(429, f"Daily limit reached ({limit} emails in 24 hours). This protects your inbox's reputation.")
    try:
        original = db.get(EmailMessage, d.reply_to_email_id) if d.reply_to_email_id else None
        in_reply_to = (original.details or {}).get("message_id") if original else None
        raw = build_raw(account.email, user.name, d, in_reply_to)
        res = Gmail(account).send(raw, thread_id=original.thread_id if original else None)
    except (GmailAuthError, GmailError) as e:
        d.status, d.error = "failed", str(e)[:500]
        db.commit()
        raise HTTPException(502, f"Gmail didn't send it: {e}") from e
    except Exception:
        db.rollback()
        d.status, d.error = "failed", "Sending failed unexpectedly. Check your Gmail Sent folder before trying again."
        db.commit()
        raise
    d.status, d.sent_at, d.error = "sent", utcnow(), None
    d.gmail_message_id, d.gmail_thread_id = res.get("id"), res.get("threadId")
    d.account_id = account.id
    if d.contact_id:
        c = db.get(Contact, d.contact_id)
        if c:
            c.last_contacted_at = d.sent_at
    if d.application_id:
        app = db.get(Application, d.application_id)
        if app:
            log_event(app, "email", f"Emailed {d.to_name or d.to_email}: {d.subject[:150]}")
    db.commit()
    return _draft_out(db, d)


# ------------------------------------------------------------------ suggestions
class Suggestion(BaseModel):
    kind: str
    application_id: int
    company: str
    role: str
    reason: str
    contact_id: int | None
    contact_name: str | None


@router.get("/outreach/suggestions", response_model=list[Suggestion])
def suggestions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    now = utcnow()
    apps = db.scalars(select(Application).where(Application.user_id == user.id)).all()
    contacts = db.scalars(select(Contact).where(Contact.user_id == user.id)).all()
    by_company: dict[str, Contact] = {}
    for c in contacts:
        if c.company:
            by_company.setdefault(norm_company(c.company), c)
    out: list[Suggestion] = []
    for a in apps:
        contact = by_company.get(norm_company(a.company))
        recent_out = db.scalar(
            select(func.max(OutboundEmail.created_at)).where(OutboundEmail.application_id == a.id)
        )
        recent_in = db.scalar(select(func.max(EmailMessage.received_at)).where(EmailMessage.application_id == a.id))
        quiet_since = max([d for d in (recent_out, recent_in) if d] or [datetime.min])
        if a.status == Status.applied and a.applied_on:
            days = (now.date() - a.applied_on).days
            if days >= 10 and (now - quiet_since).days >= 10:
                out.append(Suggestion(
                    kind="follow_up", application_id=a.id, company=a.company, role=a.role,
                    reason=f"Applied {days} days ago with no reply yet.",
                    contact_id=contact.id if contact else None, contact_name=contact.name if contact else None,
                ))
        recent_round = db.scalar(
            select(Round).where(Round.application_id == a.id, Round.scheduled_at.is_not(None), Round.scheduled_at <= now,
                                Round.scheduled_at >= now - timedelta(days=2), Round.round_type != RoundType.oa)
            .order_by(Round.scheduled_at.desc()).limit(1)
        )
        thanked = db.scalar(select(func.count(OutboundEmail.id)).where(
            OutboundEmail.application_id == a.id, OutboundEmail.kind == "thank_you",
            OutboundEmail.created_at >= now - timedelta(days=3)))
        if recent_round and not thanked and recent_round.outcome != Outcome.failed:
            out.append(Suggestion(
                kind="thank_you", application_id=a.id, company=a.company, role=a.role,
                reason=f"Interview on {recent_round.scheduled_at:%d %b}. A short thank-you helps.",
                contact_id=contact.id if contact else None, contact_name=contact.name if contact else None,
            ))
    return out
