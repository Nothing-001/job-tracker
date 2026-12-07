"""A daily copy of the database in data/backups, keeping the last BACKUP_KEEP copies, and the newest copy
mirrored to a second folder (by default your OneDrive folder, so a copy also lives off the laptop).

The copy is made with SQLite's own backup API, so it's complete and consistent even while the app is writing.
Only files named jobtracker-auto-*.db are ever deleted here: copies you (or an upgrade) made by hand are left
alone. To restore one, stop the app, copy it over backend/jobtracker.db and start the app again. A Postgres
database isn't covered (use pg_dump for that).
"""

import logging
import os
import shutil
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy.engine import make_url

from .config import get_settings

log = logging.getLogger("uvicorn.error")
PREFIX = "jobtracker-auto-"
MIRROR_FOLDER = "Job Tracker backups"


def sqlite_file(url: str) -> Path | None:
    """The database file behind a SQLite URL, or None for an in-memory or non-SQLite database."""
    u = make_url(url)
    if not u.drivername.startswith("sqlite") or not u.database or u.database == ":memory:":
        return None
    return Path(u.database).resolve()


def folder() -> Path:
    return get_settings().data_path / "backups"


def automatic_copies(where: Path | None = None) -> list[Path]:
    """This app's own copies, oldest first (the names sort by date)."""
    where = where or folder()
    return sorted(where.glob(PREFIX + "*.db")) if where.is_dir() else []


def backup_if_due(now: datetime | None = None) -> Path | None:
    """Copy the database if the newest automatic copy is older than BACKUP_HOURS; returns the new file."""
    s = get_settings()
    src = sqlite_file(s.database_url)
    if src is None or not src.is_file() or s.backup_keep <= 0:
        return None
    now = now or datetime.now()
    where = folder()
    copies = automatic_copies(where)
    if copies and now - datetime.fromtimestamp(copies[-1].stat().st_mtime) < timedelta(hours=s.backup_hours):
        return None
    where.mkdir(parents=True, exist_ok=True)
    dest = where / f"{PREFIX}{now:%Y%m%d-%H%M%S}.db"
    part = dest.with_name(dest.name + ".part")
    source = sqlite3.connect(src, timeout=30)
    try:
        target = sqlite3.connect(part)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()
    part.replace(dest)
    for old in automatic_copies(where)[: -s.backup_keep]:
        old.unlink(missing_ok=True)
    log.info("Database backed up to %s", dest)
    return dest


def mirror_folder() -> Path | None:
    """Where the newest copy is mirrored: BACKUP_MIRROR_DIR, or with "auto" (the default) a "Job Tracker backups"
    folder in your OneDrive folder when Windows has one. Empty or "off" turns the mirror off."""
    value = (get_settings().backup_mirror_dir or "").strip()
    if not value or value.lower() in ("off", "none", "0", "false"):
        return None
    if value.lower() != "auto":
        return Path(value).expanduser()
    for var in ("OneDrive", "OneDriveConsumer"):
        root = os.environ.get(var)
        if root and Path(root).is_dir():
            return Path(root) / MIRROR_FOLDER
    return None


def mirror_latest() -> Path | None:
    """Copy the newest automatic copy into the mirror folder if it isn't there yet; keep the newest BACKUP_KEEP."""
    s = get_settings()
    target = mirror_folder()
    copies = automatic_copies()
    if target is None or not copies or s.backup_keep <= 0:
        return None
    newest = copies[-1]
    dest = target / newest.name
    if dest.exists():
        return None
    target.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    shutil.copy2(newest, part)
    part.replace(dest)
    for old in automatic_copies(target)[: -s.backup_keep]:
        old.unlink(missing_ok=True)
    log.info("Database backup mirrored to %s", dest)
    return dest
