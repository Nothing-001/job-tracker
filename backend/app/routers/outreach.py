"""Contacts and outgoing email. Drafts are only ever sent by an explicit POST .../send from the user."""

import re
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import AfterValidator, BaseModel, EmailStr, Field
from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from ..access import AnyAI, Db, Me, owned, referred, require_ai_access
from ..models import Application, Contact, EmailMessage, GmailAccount, OutboundEmail, User
from ..schemas import Link, Suggestion
from ..services import outreach

router = APIRouter(prefix="/api", tags=["outreach"])

_CRLF = re.compile(r"[\r\n]")


def _one_line(v: str) -> str:
    if _CRLF.search(v):
        raise ValueError("can't contain line breaks")
    return v


Line = Annotated[str, Field(max_length=200), AfterValidator(_one_line)]
Subject = Annotated[str, Field(max_length=300), AfterValidator(_one_line)]


# ------------------------------------------------------------------ contacts
class ContactIn(BaseModel):
    name: Line = Field(min_length=1)
    email: EmailStr
    company: Line | None = None
    title: Line | None = None
    relation: str = Field(default="other", pattern="^(recruiter|referral|alumni|hiring_manager|other)$")
    linkedin_url: Link = None
    notes: str | None = Field(default=None, max_length=4000)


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
def list_contacts(db: Db, user: Me):
    return db.scalars(select(Contact).where(Contact.user_id == user.id).order_by(Contact.name)).all()


@router.post("/contacts", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(body: ContactIn, db: Db, user: Me):
    email = body.email.lower()
    _check_email_free(db, user, email)
    c = Contact(user_id=user.id, **{**body.model_dump(), "email": email})
    db.add(c)
    db.commit()
    return c


@router.put("/contacts/{cid}", response_model=ContactOut)
def update_contact(cid: int, body: ContactIn, db: Db, user: Me):
    c = owned(db, user, Contact, cid)
    email = body.email.lower()
    _check_email_free(db, user, email, c.id)
    for k, v in {**body.model_dump(), "email": email}.items():
        setattr(c, k, v)
    db.commit()
    return c


@router.delete("/contacts/{cid}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(cid: int, db: Db, user: Me):
    db.delete(owned(db, user, Contact, cid))
    db.commit()


# ------------------------------------------------------------------ drafts
class DraftCreate(BaseModel):
    kind: str = Field(default="custom", pattern="^(follow_up|thank_you|referral_request|reply|custom)$")
    to_email: EmailStr | None = None
    to_name: Line | None = None
    contact_id: int | None = None
    application_id: int | None = None
    reply_to_email_id: int | None = None
    account_id: int | None = None
    subject: Subject | None = None
    body: str | None = Field(default=None, max_length=20000)
    generate: bool = False
    instructions: str | None = Field(default=None, max_length=2000)


class DraftUpdate(BaseModel):
    to_email: EmailStr | None = None
    to_name: Line | None = None
    subject: Annotated[Subject, Field(min_length=1)] | None = None
    body: str | None = Field(default=None, min_length=1, max_length=20000)
    account_id: int | None = None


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


def _drafts(db: Session, user: User, *which: ColumnElement[bool]) -> list[DraftOut]:
    """Your drafts and sent emails, newest first, each with the inbox and the application it goes with."""
    rows = db.execute(
        select(OutboundEmail, GmailAccount.email, Application.company, Application.role)
        .outerjoin(GmailAccount, GmailAccount.id == OutboundEmail.account_id)
        .outerjoin(Application, Application.id == OutboundEmail.application_id)
        .where(OutboundEmail.user_id == user.id, *which).order_by(OutboundEmail.id.desc()).limit(300)
    )
    return [
        DraftOut(**{f: getattr(d, f) for f in DraftOut.model_fields if hasattr(d, f)}, account_email=inbox,
                 application_label=f"{company} — {role}" if company else None)
        for d, inbox, company, role in rows
    ]


def _draft(db: Session, user: User, did: int) -> DraftOut:
    return _drafts(db, user, OutboundEmail.id == did)[0]


def _account(db: Session, user: User, account_id: int | None) -> GmailAccount | None:
    """The inbox to send from: the one picked, else your default one."""
    if account_id is None:
        return outreach.default_account(db, user)
    return referred(db, user, GmailAccount, account_id, "account_id")


@router.get("/outreach/drafts", response_model=list[DraftOut])
def list_drafts(db: Db, user: Me, status_: str = Query("draft", alias="status")):
    return _drafts(db, user, *([] if status_ == "all" else [OutboundEmail.status == status_]))


@router.post("/outreach/drafts", response_model=DraftOut, status_code=status.HTTP_201_CREATED)
def create_draft(body: DraftCreate, db: Db, user: Me, llm: AnyAI):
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
        mine = require_ai_access(db, user, llm)
        written = outreach.write(db, user, mine, body.kind, body.instructions, to_name, contact, app, original)
        subject, text = subject or written.subject, written.body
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
    return _draft(db, user, d.id)


@router.patch("/outreach/drafts/{did}", response_model=DraftOut)
def update_draft(did: int, body: DraftUpdate, db: Db, user: Me):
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
    return _draft(db, user, d.id)


@router.delete("/outreach/drafts/{did}", status_code=status.HTTP_204_NO_CONTENT)
def delete_draft(did: int, db: Db, user: Me):
    d = owned(db, user, OutboundEmail, did)
    outreach.require_editable(d)
    db.delete(d)
    db.commit()


@router.post("/outreach/drafts/{did}/send", response_model=DraftOut)
def send_draft(did: int, db: Db, user: Me):
    d = owned(db, user, OutboundEmail, did)
    outreach.send(db, user, d, _account(db, user, d.account_id))
    return _draft(db, user, d.id)


# ------------------------------------------------------------------ suggestions
@router.get("/outreach/suggestions", response_model=list[Suggestion])
def suggestions(db: Db, user: Me):
    return outreach.suggestions(db, user)
