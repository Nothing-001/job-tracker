import enum
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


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

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Bumped on password change / "log out everywhere"; tokens carrying an older value stop working.
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Secret part of the calendar feed's address (None: no feed), and the time zone the dates were entered in.
    calendar_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    calendar_tz: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ResumeVersion(Base):
    __tablename__ = "resume_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Full resume source (LaTeX, Markdown or plain text). Needed for AI review and tailoring.
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Tailored versions point at the base version they were derived from and the application they target.
    parent_id: Mapped[int | None] = mapped_column(
        ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )
    application_id: Mapped[int | None] = mapped_column(
        # use_alter breaks the applications <-> resume_versions FK cycle when creating tables.
        ForeignKey("applications.id", ondelete="SET NULL", use_alter=True, name="fk_resume_application"),
        nullable=True,
    )
    # Latest AI review result (score, issues, rewrites).
    review: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # PDF to attach to applications (uploaded, or compiled from the LaTeX in `content`). Relative to DATA_DIR.
    pdf_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    parent: Mapped["ResumeVersion | None"] = relationship(remote_side="ResumeVersion.id", lazy="joined", join_depth=1)


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    company: Mapped[str] = mapped_column(String(200), index=True)
    role: Mapped[str] = mapped_column(String(200))
    role_type: Mapped[RoleType] = mapped_column(Enum(RoleType, native_enum=False), default=RoleType.sde)
    location: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    job_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[Status] = mapped_column(Enum(Status, native_enum=False), default=Status.wishlist, index=True)
    resume_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )
    applied_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    follow_up_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    jd_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # "Not yet" on the no-reply prompt: don't suggest marking it ghosted again before this day.
    ghost_snooze_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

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

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    round_type: Mapped[RoundType] = mapped_column(Enum(RoundType, native_enum=False))
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    scheduled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    outcome: Mapped[Outcome] = mapped_column(Enum(Outcome, native_enum=False), default=Outcome.pending)
    # Topics that tripped you up, e.g. ["dp", "os paging"]; feeds the failure-pattern analytics.
    struggled_topics: Mapped[list[str]] = mapped_column(JSON, default=list)
    questions: Mapped[str | None] = mapped_column(Text, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates="rounds")


class ApplicationEvent(Base):
    """Timeline entry: status changes, rounds added, etc."""

    __tablename__ = "application_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates="events")


class AIOutput(Base):
    """History of AI generations for an application: cover letters, screening answers, prep sheets, tailoring."""

    __tablename__ = "ai_outputs"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    input: Mapped[dict] = mapped_column(JSON, default=dict)
    output: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------------------------------------------------------------- settings
class UserSettings(Base):
    """Applicant profile (for form autofill), reusable answers, and job-search preferences."""

    __tablename__ = "user_settings"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    answers: Mapped[list] = mapped_column(JSON, default=list)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    discovery_ran_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # The last check: per-source counts and errors, plus which job board each auto-detected company uses.
    discovery_report: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # The day (your time) the morning summary was last sent, so it goes out once a day.
    digest_sent_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Matching state (services/ranking.py): the learned model, the meaning-score scale, the last provider comparison.
    ranking: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


# ---------------------------------------------------------------- gmail
class GmailAccount(Base):
    __tablename__ = "gmail_accounts"
    __table_args__ = (UniqueConstraint("user_id", "email", name="uq_gmail_user_email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255))
    # OAuth tokens, encrypted at rest (crypto.py).
    refresh_token_enc: Mapped[str] = mapped_column(Text)
    access_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # ok | reauth (Google revoked or expired the grant) | error
    status: Mapped[str] = mapped_column(String(20), default="ok")
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_default_sender: Mapped[bool] = mapped_column(Boolean, default=False)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Date of the newest message processed; the next sync starts a little before it.
    sync_cursor: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EmailMessage(Base):
    """A job-related email that sync looked at, what it was classified as, and what it changed."""

    __tablename__ = "email_messages"
    __table_args__ = (UniqueConstraint("account_id", "gmail_id", name="uq_email_account_msg"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True)
    gmail_id: Mapped[str] = mapped_column(String(64))
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    from_email: Mapped[str] = mapped_column(String(255), default="")
    from_name: Mapped[str] = mapped_column(String(255), default="")
    subject: Mapped[str] = mapped_column(String(500), default="")
    snippet: Mapped[str] = mapped_column(Text, default="")
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # application_received | oa_invite | interview_invite | rejection | offer | job_alert | recruiter | other
    category: Mapped[str] = mapped_column(String(30), default="other")
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    role: Mapped[str | None] = mapped_column(String(200), nullable=True)
    application_id: Mapped[int | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    action: Mapped[str | None] = mapped_column(String(300), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    processed_by: Mapped[str] = mapped_column(String(10), default="rules")  # rules | ai
    ignored: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------------------------------------------------------------- discovery
class JobPosting(Base):
    __tablename__ = "job_postings"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_posting_user_key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(60))  # e.g. workday:<tenant>/<site>, lever:<site>, adzuna, alert:linkedin, manual
    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    dedupe_key: Mapped[str] = mapped_column(String(400))
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    keyword_score: Mapped[float] = mapped_column(Float, default=0.0)
    ai_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_summary: Mapped[str | None] = mapped_column(String(500), nullable=True)
    ai_reasons: Mapped[list] = mapped_column(JSON, default=list)
    ai_gaps: Mapped[list] = mapped_column(JSON, default=list)
    # {min, max, currency, period, source: posting|adzuna|ai, confidence: low|medium|high, note} (services/pay.py)
    pay: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="new")  # new | saved | dismissed | added
    application_id: Mapped[int | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )
    # Your own rating on Discover's Rate tab: 2 good, 1 maybe, 0 no. Used to measure and train the ranking.
    label: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    labeled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # How close the posting's meaning is to your resume's (cosine similarity of their embeddings, -1..1).
    semantic_sim: Mapped[float | None] = mapped_column(Float, nullable=True)
    # The 0-100 score from the ranking you chose (keywords, keywords + meaning, or learned from you), used when
    # there's no AI review. None: the keyword score.
    rank_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Whether the job is still up (services/closing.py): when it was last found open, how many checks in a row it has
    # been missing from a listing, how many lookups of the job itself in a row said it's gone and when the last one
    # was, and when it was taken down. closed_by: "check" (the app saw it go), "you" (marked closed), "open" (you said
    # it's still open, so checks don't close it again). A closed job leaves New.
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    missed: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    gone: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    checked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(10), nullable=True)
    # For a job from an alert email (LinkedIn...): the same job on the company's own careers site, which the checks
    # follow instead. The app never reads LinkedIn itself.
    twin_source: Mapped[str | None] = mapped_column(String(60), nullable=True)
    twin_url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    # The other sources that list this same job (by link, or company + title + place), e.g. ["jsearch",
    # "alert:linkedin"]. `source` stays the first one that found it.
    also_on: Mapped[list | None] = mapped_column(JSON, nullable=True)
    # A job put up again: the id of the earlier, closed posting with the same company and title.
    repost_of: Mapped[int | None] = mapped_column(Integer, nullable=True)


class SourceStat(Base):
    """How one source has fared across checks, for the source registry: when it last worked, how often it fails."""

    __tablename__ = "source_stats"
    __table_args__ = (UniqueConstraint("user_id", "source", name="uq_source_stat_user_source"),)

    RECENT = 20  # error rate is over this many most recent checks

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(400))  # a source token: 'greenhouse:stripe', 'jsearch', 'rss:<url>'
    checks: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    recent: Mapped[list] = mapped_column(JSON, default=list)  # 1 worked, 0 failed; newest last
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_fetched: Mapped[int] = mapped_column(Integer, default=0)
    last_kept: Mapped[int] = mapped_column(Integer, default=0)


# ---------------------------------------------------------------- outreach
class Contact(Base):
    __tablename__ = "contacts"
    __table_args__ = (UniqueConstraint("user_id", "email", name="uq_contact_user_email"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(255))
    company: Mapped[str | None] = mapped_column(String(200), nullable=True)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    relation: Mapped[str] = mapped_column(String(30), default="other")  # recruiter | referral | alumni | hiring_manager | other
    linkedin_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(20), default="manual")  # manual | email
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class OutboundEmail(Base):
    """A draft or sent email. Nothing is sent until the user explicitly sends a draft."""

    __tablename__ = "outbound_emails"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("gmail_accounts.id", ondelete="SET NULL"), nullable=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("contacts.id", ondelete="SET NULL"), nullable=True)
    application_id: Mapped[int | None] = mapped_column(
        ForeignKey("applications.id", ondelete="SET NULL"), nullable=True, index=True
    )
    reply_to_email_id: Mapped[int | None] = mapped_column(
        ForeignKey("email_messages.id", ondelete="SET NULL"), nullable=True
    )
    to_email: Mapped[str] = mapped_column(String(255))
    to_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(30), default="custom")  # follow_up | thank_you | referral_request | reply | custom
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | sending | sent | failed (routers/outreach.py)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    gmail_message_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    gmail_thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PushSubscription(Base):
    """A browser (usually your phone) that gets notifications: where to send them and the keys to encrypt them with.
    The browser's push service (Google's for Chrome, Apple's, Mozilla's) delivers them without seeing their text."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    label: Mapped[str] = mapped_column(String(120), default="")  # "Android · Chrome"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(300), nullable=True)


# ---------------------------------------------------------------- alerts
class Alert(Base):
    """Something that stopped working (Gmail needs reconnecting, a backup failed, every AI provider failed, a job
    check read nothing). Open until resolved_at; a notification goes out when it starts and at most daily after."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(80))  # "backup", "ai", "ai-main", "discovery", "gmail:<address>"
    title: Mapped[str] = mapped_column(String(200))
    detail: Mapped[str] = mapped_column(String(500), default="")
    url: Mapped[str] = mapped_column(String(200), default="/settings")
    first_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
