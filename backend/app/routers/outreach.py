"""Contacts and outgoing email. Drafts are only ever sent by an explicit POST .../send from the user."""

import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..access import owned, referred, require_ai_access
from ..db import get_db
from ..llm import LLM, get_llm
from ..models import Application, Contact, EmailMessage, GmailAccount, OutboundEmail, User
from ..schemas import Suggestion, http_url
from ..security import get_current_user
from ..services import outreach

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
    c = owned(db, user, Contact, cid)
    email = body.email.lower()
    _check_email_free(db, user, email, c.id)
    for k, v in {**body.model_dump(), "email": email}.items():
        setattr(c, k, v)
    db.commit()
    return c


@router.delete("/contacts/{cid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(cid: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    db.delete(owned(db, user, Contact, cid))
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


def _account(db: Session, user: User, account_id: int | None) -> GmailAccount | None:
    """The inbox to send from: the one picked, else your default one."""
    if account_id is None:
        return outreach.default_account(db, user)
    return referred(db, user, GmailAccount, account_id, "account_id")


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
    contact = owned(db, user, Contact, body.contact_id) if body.contact_id else None
    app = referred(db, user, Application, body.application_id, "application_id") if body.application_id else None
    original = (referred(db, user, EmailMessage, body.reply_to_email_id, "reply_to_email_id")
                if body.reply_to_email_id else None)
    to_email = (body.to_email or (contact.email if contact else None) or (original.from_email if original else None))
    if not to_email:
        raise HTTPException(422, "Who is this to? Give an email address or pick a contact.")
    to_name = body.to_name or (contact.name if contact else None) or (original.from_name if original else None)
    account = _account(db, user, body.account_id)
    subject, text = body.subject, body.body
    if body.generate:
        llm = require_ai_access(db, user, llm)
        written = outreach.write(db, user, llm, body.kind, body.instructions, to_name, contact, app, original)
        subject, text = subject or written["subject"], written["body"]
    if original and not subject:
        subject = outreach.reply_subject(original)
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
    d = owned(db, user, OutboundEmail, did)
    outreach.require_editable(d)
    changes = body.model_dump(exclude_unset=True)
    if "account_id" in changes:
        _account(db, user, changes["account_id"])
    for k, v in changes.items():
        if v is not None:
            setattr(d, k, v.lower() if k == "to_email" else v)
    d.status, d.error = "draft", None
    db.commit()
    return _draft_out(db, d)


@router.delete("/outreach/drafts/{did}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(did: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = owned(db, user, OutboundEmail, did)
    outreach.require_editable(d)
    db.delete(d)
    db.commit()


@router.post("/outreach/drafts/{did}/send", response_model=DraftOut)
def send_draft(did: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    d = owned(db, user, OutboundEmail, did)
    outreach.send(db, user, d, _account(db, user, d.account_id))
    return _draft_out(db, d)


# ------------------------------------------------------------------ suggestions
@router.get("/outreach/suggestions", response_model=list[Suggestion])
def suggestions(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return outreach.suggestions(db, user)
