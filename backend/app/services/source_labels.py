"""Names for where a posting came from: job-alert senders and the sources a check reads."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import EmailMessage, JobPosting
from . import catalog
from . import sources as S
from .filters import COMPANY_KINDS
from .job_boards import JOB_BOARDS
from .mail import domain_of, from_any
from .registry import BOARDS_BY_ID


def alert_coverage(db: Session, user_id: int) -> dict[str, dict]:
    """For each alert platform: the emails Gmail sync has read from it, the jobs they added, and when the last one
    came in. A platform with no emails yet is one whose alert hasn't been switched on (or Gmail isn't connected)."""
    seen: dict[str, dict] = {}
    mails = db.execute(
        select(EmailMessage.from_email, EmailMessage.received_at)
        .where(EmailMessage.user_id == user_id, EmailMessage.category == "job_alert")
    ).all()
    for from_email, received_at in mails:
        pid = alert_platform(domain_of(from_email or ""))
        row = seen.setdefault(pid, {"emails": 0, "jobs": 0, "last_email": None})
        row["emails"] += 1
        if received_at and (row["last_email"] is None or received_at > row["last_email"]):
            row["last_email"] = received_at
    jobs = db.execute(
        select(JobPosting.source, func.count()).where(JobPosting.user_id == user_id, JobPosting.source.startswith("alert:"))
        .group_by(JobPosting.source)
    ).all()
    for source, n in jobs:
        seen.setdefault(source.partition(":")[2], {"emails": 0, "jobs": 0, "last_email": None})["jobs"] += n
    return {pid: {**row, "last_email": row["last_email"].isoformat() if row["last_email"] else None}
            for pid, row in seen.items()}


def alert_platform(sender_domain: str) -> str:
    """Which job platform sent an alert email, from the sender's domain."""
    d = sender_domain.lower()
    senders = [(b.id, b.domains) for b in JOB_BOARDS] + [("google", ("google.com",)), ("microsoft", ("microsoft.com",))]
    return next((name for name, domains in senders if from_any(d, domains)), "email")


def source_label(source: str) -> tuple[str, str | None]:
    """How the UI names where a posting came from, plus a credit link where a source asks for one."""
    kind, _, key = source.partition(":")
    if kind == "eightfold":
        comp = catalog.BY_TOKEN.get(source)
        return (f"{comp.name} careers" if comp else "Careers site"), None
    if kind == "amazon":
        return "Amazon careers", None
    if kind in COMPANY_KINDS:
        return S.platform_name(source), None
    if kind == "alert":
        names = {b.id: b.name for b in JOB_BOARDS} | {"google": "Google Careers", "microsoft": "Microsoft Careers"}
        name = names.get(key)
        return (f"{name} alert" if name else "Job-alert email"), None
    if board := BOARDS_BY_ID.get(kind):
        return board.on_jobs or board.name, board.credit
    return {
        "email": ("Job-alert email", None),
        "manual": ("Imported", None),
        "rss": (f"Feed · {key}", None),
    }.get(kind, (kind.title() or "Unknown", None))
