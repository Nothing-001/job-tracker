"""Background jobs, checked every minute: sync connected inboxes every GMAIL_SYNC_MINUTES, run job checks every
DISCOVERY_HOURS, copy the database every BACKUP_HOURS, send the morning summary once a day, and open or close
alerts (services/alerts.py) for whatever stopped or started working again.

Runs inside the API process (one loop per server). Each job uses its own DB session; a failure is logged and
retried on the next tick rather than stopping the loop.
"""

import asyncio
import json
import logging
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import alert_setup, backup, check_restore
from . import llm as llm_module
from .clock import utcnow
from .config import get_settings
from .db import SessionLocal, must_get
from .llm import LLM, get_llm
from .models import Alert, GmailAccount, PushSubscription, User, UserSettings
from .owner import get_owner, use_ai
from .services import alerts, reminders
from .services.background import Busy
from .services.discovery import run_discovery
from .services.email_sync import sync_account
from .services.fetching import has_sources
from .services.notify import note_matches, notify_new_matches, send_to_user
from .user_settings import get_user_settings, preferences_of, zone_of

log = logging.getLogger("uvicorn.error")
BACKEND = Path(__file__).resolve().parents[1]


def run_due_jobs() -> dict:
    llm = get_llm()
    started = time.monotonic()
    done = {"synced": 0, "discovered": 0, "backed_up": 0, "summaries": 0, "restore_checked": 0}
    with SessionLocal() as db:
        owner = get_owner(db)
        _backup(db, owner, done)
        _restore_check(db, owner, done)
        done["synced"] = _sync_inboxes(db, llm)
        _gmail_alerts(db)
        done["discovered"] = _check_jobs(db, llm)
        done["summaries"] = _summaries(db)
        done["alert_setup"] = _alert_setup_reminder(db, owner)
        if owner is not None:
            _ai_alerts(db, owner, llm, started)
    return done


def _due(last: datetime | None, every: timedelta) -> bool:
    return last is None or utcnow() - last >= every


def _sync_inboxes(db: Session, llm: LLM) -> int:
    synced = 0
    every = timedelta(minutes=get_settings().gmail_sync_minutes)
    for acct in db.scalars(select(GmailAccount).where(GmailAccount.status != "reauth")).all():
        if not _due(acct.last_synced_at, every):
            continue
        email = acct.email  # read now: after a failed write the session can't load it until rolled back
        try:
            sync_account(db, acct, use_ai(db, must_get(db, User, acct.user_id), llm))
            synced += 1
        except Exception:
            db.rollback()
            log.exception("Scheduled Gmail sync failed for %s", email)
    return synced


def _check_jobs(db: Session, llm: LLM) -> int:
    checked = 0
    every = timedelta(hours=get_settings().discovery_hours)
    for us in db.scalars(select(UserSettings)).all():
        if not _due(us.discovery_ran_at, every) or (not us.preferences and us.discovery_ran_at is None):
            continue  # not yet; or this account never opened job search, so nothing is fetched for it
        user = must_get(db, User, us.user_id)
        prefs = preferences_of(db, user)
        if prefs.auto_discover and has_sources(prefs):
            checked += _check_for(db, user, llm)
    return checked


def _check_for(db: Session, user: User, llm: LLM) -> bool:
    """One account's job check, with what it means for its alerts and its phone. False when it didn't run."""
    try:
        note_matches(db, user)  # what's on your list by now is no news: you've changed your settings, or run a check yourself
        result = run_discovery(db, user, use_ai(db, user, llm))
    except Busy:
        return False  # a check you started is already running
    except Exception as e:
        log.exception("Scheduled discovery failed for user %s", user.id)
        db.rollback()
        alerts.open_alert(db, user, "discovery", "The job check failed", str(e)[:300], "/discover")
        return False
    if result.fetched == 0 and result.errors:
        alerts.open_alert(db, user, "discovery", "The job check read nothing",
                          f"{len(result.errors)} sources failed, for example: {result.errors[0]}"[:500],
                          "/discover?view=sources")
    elif result.fetched:
        alerts.resolve(db, user, "discovery")
    try:
        notify_new_matches(db, user)  # your phone hears about strong matches right away
    except Exception:
        log.exception("Notifying about new matches failed for user %s", user.id)
        db.rollback()
    return True


def _backup(db: Session, owner: User | None, done: dict) -> None:
    try:
        made = backup.backup_if_due()
        backup.mirror_latest()
    except Exception as e:  # noqa: BLE001 - any failure here is worth an alert, not a crash
        log.exception("Database backup failed")
        if owner is not None:
            alerts.open_alert(db, owner, "backup", "A database backup failed", str(e)[:300],
                              "/settings?tab=status")
        return
    done["backed_up"] = int(made is not None)
    if made is not None and owner is not None:
        alerts.resolve(db, owner, "backup")


def _restore_check(db: Session, owner: User | None, done: dict) -> None:
    """Once a week (daily after a failure), rehearse restoring the newest copy, in a separate process so this one's
    database connections are never involved (app/check_restore.py). A failure opens an alert."""
    if owner is None or check_restore.newest_copy() is None or not check_restore.due():
        return
    try:
        run = subprocess.run([sys.executable, "-m", "app.check_restore", "--json"], cwd=BACKEND, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=600, check=False,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        report = json.loads((run.stdout.strip().splitlines() or ["{}"])[-1])
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        report = {"ok": False, "checked_at": datetime.now().isoformat(timespec="seconds"), "copy": None,
                  "problems": [f"The restore check couldn't run: {e}"], "warnings": []}
        check_restore.save(report)  # so it waits a day before trying again
    done["restore_checked"] = 1
    if report.get("ok"):
        alerts.resolve(db, owner, "restore")
        log.info("Restore check passed: %s", report.get("copy"))
    else:
        problem = (report.get("problems") or ["unknown"])[0]
        log.warning("Restore check failed: %s", problem)
        alerts.open_alert(db, owner, "restore", "A backup didn't restore cleanly", problem[:500],
                          "/settings?tab=status")


def _gmail_alerts(db: Session) -> None:
    """An alert per inbox that needs reconnecting; closed once it's reconnected or removed."""
    accounts = db.scalars(select(GmailAccount)).all()
    needing = {(a.user_id, f"gmail:{a.email}"): a for a in accounts if a.status == "reauth"}
    for (uid, kind), a in needing.items():
        alerts.open_alert(db, must_get(db, User, uid), kind, f"Reconnect {a.email}",
                          a.last_error or "Google stopped the connection, so this inbox isn't syncing.",
                          "/settings?tab=gmail")
    for al in db.scalars(select(Alert).where(Alert.kind.startswith("gmail:"), Alert.resolved_at.is_(None))).all():
        if (al.user_id, al.kind) not in needing:
            alerts.resolve(db, must_get(db, User, al.user_id), al.kind)


def _summaries(db: Session) -> int:
    """The morning summary, for each account with a device that takes notifications."""
    sent = 0
    users = db.scalars(select(User).where(User.id.in_(select(PushSubscription.user_id)))).all()
    for user in users:
        prefs = preferences_of(db, user)
        us = get_user_settings(db, user)
        now_local = datetime.now(zone_of(prefs, user.calendar_tz)).replace(tzinfo=None)
        if not reminders.summary_due(us, prefs, now_local):
            continue
        try:
            message = reminders.summary(db, user, prefs, now_local.date())
            if message is not None:
                sent += send_to_user(db, user, message, topic="digest")["sent"] > 0
            us.digest_sent_on = now_local.date()  # also on a quiet day: there's nothing to send until tomorrow
            db.commit()
        except Exception:
            log.exception("The morning summary failed for user %s", user.id)
            db.rollback()
    return sent


def _alert_setup_reminder(db: Session, owner: User | None) -> int:
    """Once a day, a nudge on the owner's phone while job alerts are still to be set up (alert_setup.py)."""
    if owner is None or not db.scalar(select(PushSubscription.id).where(PushSubscription.user_id == owner.id).limit(1)):
        return 0
    prefs = preferences_of(db, owner)
    now_local = datetime.now(zone_of(prefs, owner.calendar_tz)).replace(tzinfo=None)
    try:
        if not alert_setup.reminder_due(prefs, now_local):
            return 0
        message = alert_setup.reminder_message(alert_setup.remaining(db, owner.id))
        alert_setup.mark_reminded(now_local.date())  # also when nothing is left: there's nothing to say until tomorrow
        return int(message is not None and send_to_user(db, owner, message, topic="alert-setup")["sent"] > 0)
    except Exception:
        log.exception("The job-alert reminder failed")
        db.rollback()
        return 0


def _ai_alerts(db: Session, owner: User, llm: LLM, since: float) -> None:
    """From how this tick's AI calls went: every provider failing, or Claude Code failing for a reason other than
    its usage limit (so the backups answered)."""
    outcomes = llm_module.outcomes_since(since)
    if not outcomes:
        return
    if any(o.ok for o in outcomes):
        alerts.resolve(db, owner, "ai")
    elif any(o.provider == llm_module.ALL_FAILED for o in outcomes):
        why = next(o.why for o in reversed(outcomes) if o.provider == llm_module.ALL_FAILED)
        alerts.open_alert(db, owner, "ai", "The AI isn't answering", f"Every AI provider failed: {why}"[:500],
                          "/settings?tab=status")
    main = llm.members[0]
    mine = [o for o in outcomes if o.provider == main.name]
    if any(o.ok for o in mine):
        alerts.resolve(db, owner, "ai-main")
    elif fails := [o for o in mine if not o.ok and not o.limit]:
        alerts.open_alert(db, owner, "ai-main", f"{main.label} isn't working",
                          f"{fails[-1].why} The other AI providers answered meanwhile."[:500],
                          "/settings?tab=status")


async def scheduler_loop(stop: asyncio.Event) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=20)  # let the server finish starting
        return
    except TimeoutError:
        pass
    while not stop.is_set():
        try:
            await asyncio.to_thread(run_due_jobs)
        except Exception:
            log.exception("Scheduler tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except TimeoutError:
            pass
