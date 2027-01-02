"""The database's tables."""

import enum
import re
from datetime import date, datetime
from typing import Annotated

from sqlalchemy import JSON, ForeignKey, SmallInteger, String, TypeDecorator, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .clock import utcnow
from .db import Base
from .services.pay import Pay

# What most tables have. A column's type comes from its annotation (db.Base): `str` alone is text of any length, `| None`
# may be empty.
Id = Annotated[int, mapped_column(primary_key=True)]
Owner = Annotated[int, mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)]
OfApplication = Annotated[int, mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)]
Now = Annotated[datetime, mapped_column(default=utcnow)]


class PayColumn(TypeDecorator[Pay]):
    """What a job pays (services/pay.py), as JSON."""

    impl, cache_ok = JSON, True

    def process_bind_param(self, value, dialect):
        return value and value.as_dict()

    def process_result_value(self, value, dialect):
        return value and Pay(**value)


class Status(str, enum.Enum):
    wishlist = "wishlist"
    applied = "applied"
    oa = "oa"
    interviewing = "interviewing"
    offer = "offer"
    rejected = "rejected"
    withdrawn = "withdrawn"
    ghosted = "ghosted"


class RoleType(str, enum.Enum):
    sde = "sde"
    ds = "ds"
    ml = "ml"
    embedded = "embedded"
    other = "other"


class RoundType(str, enum.Enum):
    oa = "oa"
    dsa = "dsa"
    cs_fundamentals = "cs_fundamentals"
    system_design = "system_design"
    project_deep_dive = "project_deep_dive"
    ml_theory = "ml_theory"
    behavioral = "behavioral"
    hr = "hr"
    managerial = "managerial"
    other = "other"


class Outcome(str, enum.Enum):
    pending = "pending"
    cleared = "cleared"
    failed = "failed"


class User(Base):
    __tablename__ = "users"

    id: Mapped[Id]
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Bumped on password change / "log out everywhere"; tokens carrying an older value stop working.
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")
    # Secret part of the calendar feed's address (None: no feed), and the time zone the dates were entered in.
    calendar_token: Mapped[str | None] = mapped_column(String(64))
    calendar_tz: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[Now]


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[Id]
    user_id: Mapped[Owner]
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None]
    link: Mapped[str | None] = mapped_column(String(500))
    # Full resume source (LaTeX, Markdown or plain text). Needed for AI review and tailoring.
    content: Mapped[str | None]
    # Tailored versions point at the base version they were derived from and the application they target.
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("resume_versions.id", ondelete="SET NULL"))
    application_id: Mapped[int | None] = mapped_column(
        # use_alter breaks the applications <-> resume_versions FK cycle when creating tables.
        ForeignKey("applications.id", ondelete="SET NULL", use_alter=True, name="fk_resume_application"),
    )
    # Latest AI review result (score, issues, rewrites).
    review: Mapped[dict | None]
    # PDF to attach to applications (uploaded, or compiled from the LaTeX in `content`). Relative to DATA_DIR.
    pdf_path: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[Now]

    parent: Mapped["ResumeVersion | None"] = relationship(remote_side="ResumeVersion.id", lazy="joined", join_depth=1)

    @property
    def pdf_name(self) -> str:
        """What whoever you send the PDF to sees: "Kush Gupta Resume.pdf", with the company for a tailored version."""
        first = (self.content or "").strip().split("\n", 1)[0].strip("#* \r")
        who = re.fullmatch(r"[^\W\d_]+(?:[ .'-]+[^\W\d_]+){1,3}", first)
        name = f"{first.title() if first.isupper() else first} Resume" if who else "Resume"
        company = self.name.rpartition("→")[2] if self.parent_id and "→" in self.name else ""
        return " ".join(re.sub(r"[^\w .&'-]", " ", f"{name} - {company}" if company else name).split()) + ".pdf"


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[Id]
    user_id: Mapped[Owner]
    company: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(200))
    role_type: Mapped[RoleType] = mapped_column(default=RoleType.sde)
    location: Mapped[str | None] = mapped_column(String(120))
    source: Mapped[str | None] = mapped_column(String(60))
    job_url: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[Status] = mapped_column(default=Status.wishlist, index=True)
    resume_version_id: Mapped[int | None] = mapped_column(ForeignKey("resume_versions.id", ondelete="SET NULL"))
    applied_on: Mapped[date | None]
    deadline: Mapped[date | None]
    follow_up_on: Mapped[date | None]
    notes: Mapped[str | None]
    jd_text: Mapped[str | None]
    # "Not yet" on the no-reply prompt: don't suggest marking it ghosted again before this day.
    ghost_snooze_until: Mapped[date | None]
    created_at: Mapped[Now]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)

    resume_version: Mapped[ResumeVersion | None] = relationship(
        lazy="joined", foreign_keys=[resume_version_id]
    )
    rounds: Mapped[list["Round"]] = relationship(
        back_populates="application", cascade="all, delete-orphan", order_by="Round.id"
    )
    events: Mapped[list["ApplicationEvent"]] = relationship(
        back_populates="application", cascade="all, delete-orphan", order_by="ApplicationEvent.id"
    )


class Round(Base):
    __tablename__ = "rounds"

    id: Mapped[Id]
    application_id: Mapped[OfApplication]
    round_type: Mapped[RoundType]
    title: Mapped[str | None] = mapped_column(String(200))
    scheduled_at: Mapped[datetime | None]
    outcome: Mapped[Outcome] = mapped_column(default=Outcome.pending)
    # Topics that tripped you up, e.g. ["dp", "os paging"]; feeds the failure-pattern analytics.
    struggled_topics: Mapped[list[str]] = mapped_column(default=list)
    questions: Mapped[str | None]
    notes: Mapped[str | None]
    created_at: Mapped[Now]

    application: Mapped[Application] = relationship(back_populates="rounds")


class ApplicationEvent(Base):
    """Timeline entry: status changes, rounds added, etc."""

    __tablename__ = "application_events"

    id: Mapped[Id]
    application_id: Mapped[OfApplication]
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[Now]

    application: Mapped[Application] = relationship(back_populates="events")


class AIOutput(Base):
    """History of AI generations for an application: cover letters, screening answers, prep sheets, tailoring."""

    __tablename__ = "ai_outputs"

    id: Mapped[Id]
    application_id: Mapped[OfApplication]
    kind: Mapped[str] = mapped_column(String(40))
    application: Mapped[Application] = relationship()
    input: Mapped[dict] = mapped_column(default=dict)
    output: Mapped[dict] = mapped_column(default=dict)
    created_at: Mapped[Now]


# ---------------------------------------------------------------- settings
class UserSettings(Base):
    """Applicant profile (for form autofill), reusable answers, and job-search preferences."""

    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    profile: Mapped[dict] = mapped_column(default=dict)
    answers: Mapped[list] = mapped_column(default=list)
    preferences: Mapped[dict] = mapped_column(default=dict)
    discovery_ran_at: Mapped[datetime | None]
    # The last check: per-source counts and errors, plus which job board each auto-detected company uses. A quarter of a
    # megabyte with every company ticked, so it's read only when asked for, not with the rest of the row.
    discovery_report: Mapped[dict | None] = mapped_column(deferred=True)
    # The day (your time) the morning summary was last sent, so it goes out once a day.
    digest_sent_on: Mapped[date | None]
    # Matching state (services/ranking.py): the learned model, the meaning-score scale, the last provider comparison.
    ranking: Mapped[dict | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------- gmail
class GmailAccount(Base):
    __tablename__ = "gmail_accounts"
    __table_args__ = (UniqueConstraint("user_id", "email", name="uq_gmail_user_email"),)

    id: Mapped[Id]
    user_id: Mapped[Owner]
    email: Mapped[str] = mapped_column(String(255))
    # OAuth tokens, encrypted at rest (crypto.py).
    refresh_token_enc: Mapped[str]
    access_token_enc: Mapped[str | None]
    access_expires_at: Mapped[datetime | None]
    # ok | reauth (Google revoked or expired the grant) | error
    status: Mapped[str] = mapped_column(String(20), default="ok")
    last_error: Mapped[str | None] = mapped_column(String(500))
    is_default_sender: Mapped[bool] = mapped_column(default=False)
    last_synced_at: Mapped[datetime | None]
    # Date of the newest message processed; the next sync starts a little before it.
    sync_cursor: Mapped[datetime | None]
    created_at: Mapped[Now]


class EmailMessage(Base):
    """A job-related email that sync looked at, what it was classified as, and what it changed."""

    __tablename__ = "email_messages"
    __table_args__ = (UniqueConstraint("account_id", "gmail_id", name="uq_email_account_msg"),)

    id: Mapped[Id]
    user_id: Mapped[Owner]
    account_id: Mapped[int] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    gmail_id: Mapped[str] = mapped_column(String(64))
    thread_id: Mapped[str | None] = mapped_column(String(64))
    from_email: Mapped[str] = mapped_column(String(255), default="")
    from_name: Mapped[str] = mapped_column(String(255), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    snippet: Mapped[str] = mapped_column(default="")
    received_at: Mapped[datetime] = mapped_column(default=utcnow)
    # application_received | oa_invite | interview_invite | rejection | offer | job_alert | recruiter | other
    category: Mapped[str] = mapped_column(String(30), default="other")
    company: Mapped[str | None] = mapped_column(String(200))
    role: Mapped[str | None] = mapped_column(String(200))
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), index=True)
    action: Mapped[str | None] = mapped_column(String(300))
    details: Mapped[dict] = mapped_column(default=dict)
    processed_by: Mapped[str] = mapped_column(String(10), default="rules")  # rules | ai
    ignored: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[Now]


# ---------------------------------------------------------------- discovery
class JobPosting(Base):
    __tablename__ = "job_postings"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_posting_user_key"),)

    id: Mapped[Id]
    user_id: Mapped[Owner]
    source: Mapped[str] = mapped_column(String(300))  # e.g. workday:<tenant>/<site>, lever:<site>, adzuna, alert:linkedin, manual
    external_id: Mapped[str | None] = mapped_column(String(120))
    dedupe_key: Mapped[str] = mapped_column(String(400))
    url: Mapped[str | None] = mapped_column(String(1000))
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None]
    posted_at: Mapped[datetime | None]
    fetched_at: Mapped[datetime] = mapped_column(default=utcnow)
    keyword_score: Mapped[float] = mapped_column(default=0.0)
    ai_score: Mapped[int | None]
    # Who reviewed it: a provider's name in llm.py. None before 24 Dec 2026; "opening" for a review from a long job's opening
    # alone (until 25 Dec), which Claude makes again as it does a backup's.
    ai_by: Mapped[str | None] = mapped_column(String(20))
    # What the AI knew about you when it reviewed it: a fingerprint of your resume and search (matching.about_you). When
    # yours is another one now, the review is made again.
    ai_basis: Mapped[str | None] = mapped_column(String(12))
    ai_summary: Mapped[str | None] = mapped_column(String(500))
    ai_reasons: Mapped[list] = mapped_column(default=list)
    ai_gaps: Mapped[list] = mapped_column(default=list)
    pay: Mapped[Pay | None] = mapped_column(PayColumn)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | saved | dismissed | added | expired | copy (same_as)
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"))
    # Your own rating on Discover's Rate tab: 2 good, 1 maybe, 0 no. Used to measure and train the ranking.
    label: Mapped[int | None] = mapped_column(SmallInteger)
    labeled_at: Mapped[datetime | None]
    # How close the posting's meaning is to your resume's (cosine similarity of their embeddings, -1..1).
    semantic_sim: Mapped[float | None]
    # The 0-100 score from the ranking you chose (keywords, keywords + meaning, or learned from you), used when
    # there's no AI review. None: the keyword score.
    rank_score: Mapped[float | None]
    # What the AI makes of the title, company and place alone, 0-100 (matching.look_at_titles). It decides which jobs the
    # AI reads whole first; it's never shown.
    title_score: Mapped[int | None] = mapped_column(SmallInteger)
    # Whether the job is still up (services/closing.py): when it was last found open, how many checks in a row it has
    # been missing from a listing, how many lookups of the job itself in a row said it's gone and when the last one
    # was, and when it was taken down. closed_by: "check" (the app saw it go), "you" (marked closed), "open" (you said
    # it's still open, so checks don't close it again). A closed job leaves New.
    seen_at: Mapped[datetime | None]
    missed: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    gone: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    checked_at: Mapped[datetime | None]
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[str | None] = mapped_column(String(10))
    # For a job from an alert email (LinkedIn...): the same job on the company's own careers site, which the checks
    # follow instead. The app never reads LinkedIn itself.
    twin_source: Mapped[str | None] = mapped_column(String(300))
    twin_url: Mapped[str | None] = mapped_column(String(1000))
    page_read_at: Mapped[datetime | None]  # when a page that only lists the job was read for the way there (services/originals.py)
    # How many companies that page's site shows this very text for, from 3 up: it's made from a template, and there may be no
    # opening behind it (same.mark_templates). None for any other.
    same_text: Mapped[int | None] = mapped_column(SmallInteger)
    # The other sources that list this same job (by link, or company + title + place), e.g. ["jsearch",
    # "alert:linkedin"]. `source` stays the first one that found it.
    also_on: Mapped[list | None]
    # A job put up again: the id of the earlier, closed posting with the same company and title.
    repost_of: Mapped[int | None]
    # Another listing of a job that has a card already (services/same.py): the card's id, with the status "copy". Its own id: you
    # said that it's a job of its own.
    same_as: Mapped[int | None]
    # What a card has from another listing of its job, having had none itself: {"twin_url": that listing's id, "description": ..., "pay": ...}.
    taken: Mapped[dict | None]
    dismissed_at: Mapped[datetime | None]  # a listing of the same job that was there by then, and that you left, stays
    # When a check first found it among your matches, which Discover opens with: you're told about a job once (notify.note_matches).
    matched_at: Mapped[datetime | None]


class StatedPay(Base):
    """What an engineering job in India pays in rupees, where its posting said so. Checks keep every one they see, also of
    jobs that don't fit your search, and the AI estimates other jobs' pay from the closest (services/pay_estimates.py)."""

    __tablename__ = "stated_pay"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_stated_pay_user_key"),)

    id: Mapped[Id]
    user_id: Mapped[Owner]
    key: Mapped[str] = mapped_column(String(400))  # postings.dedupe_key: company, title and place
    company: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    years: Mapped[int | None] = mapped_column(SmallInteger)  # of experience it asks for
    pay: Mapped[Pay] = mapped_column(PayColumn)
    seen_at: Mapped[Now]


class SourceStat(Base):
    """How one source has fared across checks, for the source registry: when it last worked, how often it fails."""

    __tablename__ = "source_stats"
    __table_args__ = (UniqueConstraint("user_id", "source", name="uq_source_stat_user_source"),)

    RECENT = 20  # error rate is over this many most recent checks

    id: Mapped[Id]
    user_id: Mapped[Owner]
    source: Mapped[str] = mapped_column(String(400))  # a source token: 'greenhouse:stripe', 'jsearch', 'rss:<url>'
    checks: Mapped[int] = mapped_column(default=0)
    failures: Mapped[int] = mapped_column(default=0)
    recent: Mapped[list] = mapped_column(default=list)  # 1 worked, 0 failed; newest last
    last_ok_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(500))
    last_error_at: Mapped[datetime | None]
    last_fetched: Mapped[int] = mapped_column(default=0)
    last_kept: Mapped[int] = mapped_column(default=0)


# ---------------------------------------------------------------- outreach
class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("user_id", "email", name="uq_contact_user_email"),)

    id: Mapped[Id]
    user_id: Mapped[Owner]
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255))
    company: Mapped[str | None] = mapped_column(String(200))
    title: Mapped[str | None] = mapped_column(String(200))
    relation: Mapped[str] = mapped_column(String(30), default="other")  # recruiter | referral | alumni | hiring_manager | other
    linkedin_url: Mapped[str | None] = mapped_column(String(500))
    notes: Mapped[str | None]
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | email
    last_contacted_at: Mapped[datetime | None]
    created_at: Mapped[Now]


class OutboundEmail(Base):
    """A draft or sent email. Nothing is sent until the user explicitly sends a draft."""

    __tablename__ = "outbound_emails"

    id: Mapped[Id]
    user_id: Mapped[Owner]
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="SET NULL"))
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"))
    application_id: Mapped[int | None] = mapped_column(ForeignKey("applications.id", ondelete="SET NULL"), index=True)
    reply_to_email_id: Mapped[int | None] = mapped_column(ForeignKey("email_messages.id", ondelete="SET NULL"))
    to_email: Mapped[str] = mapped_column(String(255))
    to_name: Mapped[str | None] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str]
    kind: Mapped[str] = mapped_column(String(30), default="custom")  # follow_up | thank_you | referral_request | reply | custom
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | sending | sent | failed (services/outreach.py)
    error: Mapped[str | None] = mapped_column(String(500))
    gmail_message_id: Mapped[str | None] = mapped_column(String(64))
    gmail_thread_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[Now]
    sent_at: Mapped[datetime | None]


class PushSubscription(Base):
    """A browser (usually your phone) that gets notifications: where to send them and the keys to encrypt them with.
    The browser's push service (Google's for Chrome, Apple's, Mozilla's) delivers them without seeing their text."""

    __tablename__ = "push_subscriptions"

    id: Mapped[Id]
    user_id: Mapped[Owner]
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    label: Mapped[str] = mapped_column(String(120), default="")  # "Android · Chrome"
    created_at: Mapped[Now]
    last_sent_at: Mapped[datetime | None]
    last_error: Mapped[str | None] = mapped_column(String(300))


# ---------------------------------------------------------------- alerts
class Alert(Base):
    """Something that stopped working (Gmail needs reconnecting, a backup failed, every AI provider failed, a job
    check read nothing). Open until resolved_at; a notification goes out when it starts and at most daily after."""

    __tablename__ = "alerts"

    id: Mapped[Id]
    user_id: Mapped[Owner]
    kind: Mapped[str] = mapped_column(String(80))  # "backup", "ai", "ai-main", "discovery", "gmail:<address>"
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str] = mapped_column(String(200), default="/settings")
    first_at: Mapped[datetime] = mapped_column(default=utcnow)
    last_at: Mapped[datetime] = mapped_column(default=utcnow)
    notified_at: Mapped[datetime | None]
    resolved_at: Mapped[datetime | None]
