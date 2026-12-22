"""Read new job emails from a connected inbox and update the pipeline.

Only messages matching mail.JOB_QUERY are fetched. Each one is classified (AI when allowed, rules otherwise),
matched to an application by company (one is created if needed), and the application moves forward:
confirmation → Applied, assessment → OA round, interview → Interviewing round, rejection/offer → closed.
Status never moves backwards. Every change is written to the application's timeline with the email subject.
"""

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from .. import ai_models as M
from .. import prompts as P
from ..clock import utcnow
from ..config import get_settings
from ..db import must_get
from ..llm import LLM, LLMError, complete_checked
from ..models import Application, Contact, EmailMessage, GmailAccount, Outcome, Round, RoundType, Status, User
from ..pipeline import CLOSED, advance_to, guess_role_type, log_event, new_application, set_status
from ..textutil import norm_company, parse_iso, tokens
from .gmail import Gmail, GmailAuthError, GmailError, GmailQuotaError
from .mail import (
    JOB_QUERY,
    ParsedEmail,
    alert_postings_rules,
    assessment_link,
    classify_rules,
    guess_company,
    guess_role,
    is_noise,
    is_person,
    parse_gmail_message,
)
from .postings import add_postings
from .source_labels import alert_platform
from .sources import RawPosting

log = logging.getLogger("uvicorn.error")

TRACKING = {"application_received", "oa_invite", "interview_invite", "rejection", "offer"}
INITIAL_STATUS = {
    "application_received": Status.applied,
    "oa_invite": Status.oa,
    "interview_invite": Status.interviewing,
    "rejection": Status.rejected,
    "offer": Status.offer,
}


@dataclass
class SyncResult:
    account: str
    fetched: int = 0
    new: int = 0
    updated: int = 0
    created: int = 0
    postings: int = 0
    waiting: int = 0  # new emails left for the next sync (a backlog is read a sync at a time, oldest first)
    errors: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ matching
def find_application(db: Session, user: User, company: str | None, role: str | None) -> Application | None:
    target = norm_company(company)
    if not target:
        return None
    apps = db.scalars(
        select(Application).where(Application.user_id == user.id).options(selectinload(Application.events))
    ).all()
    matches = []
    for a in apps:
        have = norm_company(a.company)
        if not have:
            continue
        if have == target or (min(len(have), len(target)) >= 4 and (have in target or target in have)):
            matches.append(a)
    if not matches:
        return None
    role_tokens = set(tokens(role))

    def rank(a: Application):
        overlap = len(role_tokens & set(tokens(a.role))) if role_tokens else 0
        return (a.status not in CLOSED, overlap, a.updated_at or datetime.min)

    return max(matches, key=rank)


def _parse_when(value: str) -> datetime | None:
    dt = parse_iso(value)
    if dt and dt.year < 2000:
        return None
    return dt


# ------------------------------------------------------------------ applying one email
def apply_email(db: Session, user: User, em: EmailMessage, parsed: ParsedEmail, extracted: dict) -> None:
    cat = em.category
    if cat == "recruiter":
        _save_contact(db, user, parsed, em.company)
        em.action = "Saved sender as a contact"
        return
    if cat not in TRACKING:
        return
    app = find_application(db, user, em.company, em.role)
    when = parsed.date.date()
    if app is None:
        if not em.company:
            em.action = "Couldn't tell which company this is about; not linked"
            return
        app = new_application(
            user.id, "email", f"Created from email: {parsed.subject[:200]}",
            company=em.company,
            role=em.role or "Role from email",
            role_type=guess_role_type(em.role),
            source="email",
            status=INITIAL_STATUS[cat],
            applied_on=when,
            notes=f"Added automatically from an email ({parsed.date:%d %b %Y}).",
        )
        db.add(app)
        db.flush()
        em.application_id = app.id
        em.action = f"Created application ({INITIAL_STATUS[cat].value})"
        if cat in ("oa_invite", "interview_invite"):
            _add_round(app, cat, em, extracted)
        return

    em.application_id = app.id
    note = " (from email)"
    changed = False
    if cat == "application_received":
        if app.applied_on is None:
            app.applied_on = when
        changed = advance_to(app, Status.applied, when, note)
    elif cat in ("oa_invite", "interview_invite"):
        added = _add_round(app, cat, em, extracted)
        changed = advance_to(app, Status.oa if cat == "oa_invite" else Status.interviewing, when, note) or added
    elif cat == "rejection":
        if app.status not in (Status.offer, Status.rejected):
            changed = set_status(app, Status.rejected, when, note)
    elif cat == "offer":
        changed = set_status(app, Status.offer, when, note)
    log_event(app, "email", f"Email ({cat.replace('_', ' ')}): {parsed.subject[:200]}")
    em.action = (f"Updated {app.company}: {app.status.value}" if changed else f"Linked to {app.company}")


def _add_round(app: Application, cat: str, em: EmailMessage, extracted: dict) -> bool:
    rtype = RoundType.oa if cat == "oa_invite" else RoundType.other
    when = _parse_when(extracted.get("deadline") or "") if cat == "oa_invite" else _parse_when(extracted.get("event_time") or "")
    # A reminder about the same assessment/interview shouldn't create a second round.
    for r in app.rounds:
        if r.round_type == rtype and r.outcome == Outcome.pending:
            if when and not r.scheduled_at:
                r.scheduled_at = when
            return False
    link = extracted.get("link") or ""
    app.rounds.append(
        Round(
            round_type=rtype,
            title="Online assessment (from email)" if rtype == RoundType.oa else "Interview (from email)",
            scheduled_at=when,
            outcome=Outcome.pending,
            struggled_topics=[],
            notes=f"From email: {em.subject[:200]}" + (f"\nLink: {link}" if link else ""),
        )
    )
    return True


def _save_contact(db: Session, user: User, parsed: ParsedEmail, company: str | None) -> None:
    if not parsed.from_email or not is_person(parsed):
        return
    exists = db.scalar(select(Contact).where(Contact.user_id == user.id, Contact.email == parsed.from_email))
    if exists:
        return
    db.add(
        Contact(
            user_id=user.id,
            name=(parsed.from_name or parsed.from_email.split("@")[0])[:200],
            email=parsed.from_email[:255],
            company=(company or None) and company[:200],
            relation="recruiter",
            source="email",
            notes=f"Wrote to you on {parsed.date:%d %b %Y}: {parsed.subject[:200]}",
        )
    )


# ------------------------------------------------------------------ AI pass
EMAIL_BATCH = 8  # emails per AI request
EMAIL_BATCH_SMALL = 3  # when a free backup answers: free tiers cap tokens per request


def ai_classify(llm: LLM, parsed: list[ParsedEmail]) -> tuple[dict[str, M.EmailItem], list[M.AlertPosting]]:
    """Sort emails with the AI. Job-alert digests only need their jobs listed, which the light model does well;
    everything else (confirmations, tests, interviews, offers, recruiters) goes to the main model."""
    items: dict[str, M.EmailItem] = {}
    postings: list[M.AlertPosting] = []
    today = utcnow().strftime("%Y-%m-%d")
    alerts = [p for p in parsed if classify_rules(p) == "job_alert"]
    others = [p for p in parsed if classify_rules(p) != "job_alert"]
    for group, tier, body in ((others, None, 2500), (alerts, "light", 3000)):
        i = 0
        while i < len(group):
            # Sized per batch: if Claude hits its limit partway through, the rest go in batches a free backup takes.
            size = EMAIL_BATCH_SMALL if getattr(llm, "small_requests", False) else EMAIL_BATCH
            batch, i = group[i : i + size], i + size
            emails = [
                {
                    "id": p.gmail_id,
                    "from": f"{p.from_name} <{p.from_email}>",
                    "date": p.date.isoformat(timespec="minutes"),
                    "subject": p.subject,
                    "body": p.text[:body],
                    "links": p.links,
                }
                for p in batch
            ]
            try:
                out = M.EmailBatchOut.model_validate(
                    complete_checked(llm, P.EMAIL_SYSTEM, P.email_prompt(emails, today), P.EMAIL_SCHEMA,
                                     M.EmailBatchOut.model_validate, task="email", tier=tier)
                )
            except (LLMError, ValidationError) as e:
                log.warning("AI email classification failed, using rules for this batch: %s", e)
                continue
            ids = {p.gmail_id for p in batch}
            for it in out.emails:
                if it.id in ids:
                    items[it.id] = it
            postings += [p for p in out.postings if p.email_id in ids]
    return items, postings


# ------------------------------------------------------------------ sync
# Every email since the last sync is listed (listing is cheap: 5 quota units per 500 ids), then the oldest `limit`
# not yet stored are read. The cursor moves only to the newest email read, so whatever is older and still unread
# can't fall behind it: a backlog (a new inbox's first 45 days, a week away) drains over the next syncs.
LIST_MAX = 20_000

_sync_locks: dict[int, threading.Lock] = {}
_sync_locks_guard = threading.Lock()


def sync_account(db: Session, account: GmailAccount, llm: LLM | None, gmail: Gmail | None = None, limit: int = 100) -> SyncResult:
    """Read new job emails from one inbox. One sync per inbox at a time: the scheduled sync and Sync now would
    otherwise read, and try to store, the same emails twice."""
    with _sync_locks_guard:
        lock = _sync_locks.setdefault(account.id, threading.Lock())
    if not lock.acquire(blocking=False):
        busy = SyncResult(account=account.email)
        busy.errors.append("This inbox is already being synced; its new emails show up when that finishes.")
        return busy
    try:
        return _sync_account(db, account, llm, gmail, limit)
    finally:
        lock.release()


def _sync_account(db: Session, account: GmailAccount, llm: LLM | None, gmail: Gmail | None, limit: int) -> SyncResult:
    user = must_get(db, User, account.user_id)
    result = SyncResult(account=account.email)
    gmail = gmail or Gmail(account)
    try:
        fresh, listed = _list_new(db, account, gmail, limit, result)
    except GmailError as e:
        _set_state(account, e)
        db.commit()
        result.errors.append(str(e))
        return result
    parsed, stopped = _read(gmail, fresh)
    fault = None if isinstance(stopped, GmailQuotaError) else stopped  # out of quota isn't a fault: the next sync carries on
    if stopped:
        result.errors.append(str(stopped))
    if stopped and not parsed:
        _set_state(account, fault)
        db.commit()
        return result
    result.fetched = listed
    found = _sort(parsed, llm)
    for p in parsed:
        _store(db, user, account, p, found, result)
    if raws := _alert_jobs(parsed, found):
        result.postings = len(add_postings(db, user, raws))
    if parsed and not stopped:
        account.sync_cursor = max(p.date for p in parsed)
    account.last_synced_at = utcnow()
    _set_state(account, fault)
    db.commit()
    return result


def _set_state(account: GmailAccount, fault: GmailError | None) -> None:
    """How the inbox is doing, as Settings shows it. "reauth": Google stopped the connection, so you have to reconnect."""
    account.status = "ok" if fault is None else "reauth" if isinstance(fault, GmailAuthError) else "error"
    account.last_error = None if fault is None else str(fault)[:500]


def _list_new(db: Session, account: GmailAccount, gmail: Gmail, limit: int, result: SyncResult) -> tuple[list[str], int]:
    """The emails to read now, oldest first, and how many matched in all."""
    since = account.sync_cursor or (utcnow() - timedelta(days=get_settings().gmail_initial_days))
    ids = gmail.list_ids(f"{JOB_QUERY} after:{int((since - timedelta(days=1)).timestamp())}", limit=LIST_MAX)
    seen = set(
        db.scalars(select(EmailMessage.gmail_id).where(EmailMessage.account_id == account.id, EmailMessage.gmail_id.in_(ids)))
    ) if ids else set()
    unseen = list(dict.fromkeys(i for i in ids if i not in seen))  # newest first; Gmail's pages can repeat an id
    fresh = unseen[-limit:]  # the oldest ones: the rest wait for the next sync, after the cursor
    result.waiting = len(unseen) - len(fresh)
    if len(ids) >= LIST_MAX:
        log.warning("%s has over %d matching emails since its last sync; older ones aren't reached", account.email, LIST_MAX)
        result.errors.append(f"Over {LIST_MAX} job emails since the last sync: the oldest of them were skipped.")
    return fresh[::-1], len(ids)


def _read(gmail: Gmail, ids: list[str]) -> tuple[list[ParsedEmail], GmailError | None]:
    """Read the emails one by one. If Gmail stops answering part-way, the ones already read are kept and the rest are
    read on the next sync (the cursor only moves once a sync got everything it set out to read)."""
    got: list[ParsedEmail] = []
    stopped: GmailError | None = None
    for gid in ids:
        try:
            got.append(parse_gmail_message(gmail.get(gid)))
        except GmailError as e:
            stopped = e
            break
    return sorted(got, key=lambda p: p.date), stopped


@dataclass
class _Sorted:
    """What the new emails turned out to be."""

    noise: set[str]  # ids of LinkedIn's account notices, marketing
    alerts: dict[str, list[dict]]  # job-alert digests whose job links the rules could read
    by_ai: dict[str, M.EmailItem]
    ai_jobs: list[M.AlertPosting]  # jobs the AI found in the other digests

    def category(self, p: ParsedEmail) -> str:
        if p.gmail_id in self.noise:
            return "other"
        if p.gmail_id in self.alerts:
            return "job_alert"
        ai = self.by_ai.get(p.gmail_id)
        return ai.category if ai else classify_rules(p)


def _sort(parsed: list[ParsedEmail], llm: LLM | None) -> _Sorted:
    """Only what the rules can't settle goes to the AI: noise is filed as "other", and job-alert digests whose job
    links the rules can read (LinkedIn, Naukri, Indeed…) are read by them."""
    noise = {p.gmail_id for p in parsed if is_noise(p)}
    alerts = {p.gmail_id: jobs for p in parsed
              if p.gmail_id not in noise and classify_rules(p) == "job_alert" and (jobs := alert_postings_rules(p))}
    to_ai = [p for p in parsed if p.gmail_id not in noise and p.gmail_id not in alerts]
    by_ai, ai_jobs = ai_classify(llm, to_ai) if llm and to_ai else ({}, [])
    return _Sorted(noise, alerts, by_ai, ai_jobs)


def _store(db: Session, user: User, account: GmailAccount, p: ParsedEmail, found: _Sorted, result: SyncResult) -> None:
    """Keep the email with what it turned out to be, and let it update your applications."""
    if db.scalar(select(EmailMessage.id).where(EmailMessage.account_id == account.id, EmailMessage.gmail_id == p.gmail_id)):
        return  # stored since this sync began (another app window's sync, say)
    ai, category = found.by_ai.get(p.gmail_id), found.category(p)
    company = (ai.company if ai else None) or (guess_company(p) if category != "job_alert" else None)
    role = (ai.role if ai else None) or guess_role(p)
    extracted = {
        "event_time": ai.event_time if ai else "",
        "deadline": ai.deadline if ai else "",
        "link": (ai.link if ai else None) or assessment_link(p) or "",
        "summary": ai.summary if ai else "",
        "message_id": p.message_id or "",
    }
    em = EmailMessage(
        user_id=user.id,
        account_id=account.id,
        gmail_id=p.gmail_id,
        thread_id=p.thread_id,
        from_email=p.from_email[:255],
        from_name=p.from_name[:255],
        subject=p.subject[:500],
        snippet=(p.snippet or p.text[:300])[:1000],
        received_at=p.date,
        category=category,
        company=(company or None) and company[:200],
        role=(role or None) and role[:200],
        details=extracted,
        processed_by="ai" if ai else "rules",
    )
    db.add(em)
    db.flush()
    try:
        apply_email(db, user, em, p, extracted)
    except Exception as e:  # one odd email must not stop the sync
        log.exception("Couldn't apply email %s", p.gmail_id)
        em.action = f"Not applied: {e}"[:300]
    action = em.action or ""
    result.new += 1
    result.updated += bool(em.application_id and action.startswith("Updated"))
    result.created += action.startswith("Created")


def _alert_jobs(parsed: list[ParsedEmail], found: _Sorted) -> list[RawPosting]:
    """The jobs in alert digests (LinkedIn, Naukri, company careers sites…), for Discover. The AI reads them when it
    can; otherwise the job links are pulled out of the email directly."""
    sent_by = {p.gmail_id: f"alert:{alert_platform(p.domain)}" for p in parsed}
    raws = [RawPosting(source=sent_by.get(a.email_id, "alert:email"), title=a.title, company=a.company,
                       location=a.location or None, url=a.url or None) for a in found.ai_jobs]
    read_by_ai = {a.email_id for a in found.ai_jobs}
    for p in parsed:
        if p.gmail_id not in read_by_ai and found.category(p) == "job_alert":
            raws += [RawPosting(source=sent_by[p.gmail_id], title=j["title"], company=j["company"],
                                location=j["location"] or None, url=j["url"])
                     for j in found.alerts.get(p.gmail_id) or alert_postings_rules(p)]
    return raws
