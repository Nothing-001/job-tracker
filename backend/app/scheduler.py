"""Background jobs: sync connected inboxes every GMAIL_SYNC_MINUTES, run discovery every DISCOVERY_HOURS and
copy the database to data/backups every BACKUP_HOURS.

Runs inside the API process (one loop per server). Each job uses its own DB session; a failure is logged and
retried on the next tick rather than stopping the loop.
"""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import select

from . import backup
from .config import get_settings
from .db import SessionLocal
from .llm import get_llm
from .models import GmailAccount, User, UserSettings, utcnow
from .routers.ai import use_ai
from .services.discovery import DiscoveryBusy, has_sources, run_discovery
from .services.email_sync import sync_account
from .services.notify import notify_new_matches
from .user_settings import preferences_of

log = logging.getLogger("uvicorn.error")


def run_due_jobs() -> dict:
    s = get_settings()
    llm = get_llm()
    done = {"synced": 0, "discovered": 0, "backed_up": 0}
    try:
        done["backed_up"] = int(backup.backup_if_due() is not None)
        backup.mirror_latest()
    except Exception:
        log.exception("Database backup failed")
    with SessionLocal() as db:
        now = utcnow()
        accounts = db.scalars(select(GmailAccount).where(GmailAccount.status != "reauth")).all()
        for acct in accounts:
            if acct.last_synced_at and now - acct.last_synced_at < timedelta(minutes=s.gmail_sync_minutes):
                continue
            user = db.get(User, acct.user_id)
            try:
                sync_account(db, acct, use_ai(db, user, llm))
                done["synced"] += 1
            except Exception:
                log.exception("Scheduled Gmail sync failed for %s", acct.email)
                db.rollback()
        for us in db.scalars(select(UserSettings)).all():
            if us.discovery_ran_at and now - us.discovery_ran_at < timedelta(hours=s.discovery_hours):
                continue
            if not us.preferences and us.discovery_ran_at is None:
                continue  # never opened job search: don't fetch on behalf of an idle account
            user = db.get(User, us.user_id)
            prefs = preferences_of(db, user)
            if not prefs.auto_discover or not has_sources(prefs):
                continue
            try:
                result = run_discovery(db, user, use_ai(db, user, llm))
                done["discovered"] += 1
            except DiscoveryBusy:
                continue  # a check you started is already running
            except Exception:
                log.exception("Scheduled discovery failed for user %s", user.id)
                db.rollback()
                continue
            try:
                notify_new_matches(db, user, result.new_ids)  # your phone hears about strong matches right away
            except Exception:
                log.exception("Notifying about new matches failed for user %s", user.id)
                db.rollback()
    return done


async def scheduler_loop(stop: asyncio.Event) -> None:
    try:
        await asyncio.wait_for(stop.wait(), timeout=20)  # let the server finish starting
        return
    except asyncio.TimeoutError:
        pass
    while not stop.is_set():
        try:
            await asyncio.to_thread(run_due_jobs)
        except Exception:
            log.exception("Scheduler tick failed")
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            pass
