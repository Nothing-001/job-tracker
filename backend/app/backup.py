"""A daily copy of the database in data/backups, keeping the last BACKUP_KEEP copies, and the newest copy
mirrored to a second folder (by default your OneDrive folder, so a copy also lives off the laptop).

The copy is made with SQLite's own backup API, so it's complete and consistent even while the app is writing.
Each copy is checked as soon as it's made (verify): it must open, pass SQLite's integrity check and hold every
table with at least as many applications as the live database had. A copy that fails is deleted and the failure
reported, so the newest copy on disk is always a good one.

Before a database upgrade (app/migrate.py) a copy named jobtracker-before-upgrade-*.db is made too; the newest
three of those are kept. Only these two kinds of copy are ever deleted here: copies you made by hand are left
alone. To restore one: stop the app, delete jobtracker.db-wal and jobtracker.db-shm next to jobtracker.db if
they exist, copy the backup over backend/jobtracker.db and start the app again. A Postgres database isn't
covered (use pg_dump for that).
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
UPGRADE_PREFIX = "jobtracker-before-upgrade-"
UPGRADE_KEEP = 3
MIRROR_FOLDER = "Job Tracker backups"


class BackupError(RuntimeError):
    """A copy couldn't be made, or the copy made doesn't hold up."""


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


def backup_if_due(now: datetime | None = None, force: bool = False) -> Path | None:
    """Copy the database if the newest automatic copy is older than BACKUP_HOURS (or `force`); returns the new
    file. Raises BackupError if the copy fails its check."""
    s = get_settings()
    src = sqlite_file(s.database_url)
    if src is None or not src.is_file() or s.backup_keep <= 0:
        return None
    now = now or datetime.now()
    where = folder()
    copies = automatic_copies(where)
    if not force and copies and now - datetime.fromtimestamp(copies[-1].stat().st_mtime) < timedelta(hours=s.backup_hours):
        return None
    dest, check = _copy(src, where / f"{PREFIX}{now:%Y%m%d-%H%M%S}.db")
    for old in automatic_copies(where)[: -s.backup_keep]:
        old.unlink(missing_ok=True)
    log.info("Database backed up to %s (checked: %s)", dest, describe(check))
    return dest


def _copy(src: Path, dest: Path) -> tuple[Path, dict]:
    """Copy with SQLite's backup API into dest (via a .part file), as one self-contained file, and check it."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    part.unlink(missing_ok=True)
    source = sqlite3.connect(src, timeout=30)
    try:
        target = sqlite3.connect(part)
        try:
            source.backup(target)
            # The live database uses a write-ahead log; the copy shouldn't need one, so it stays a single file.
            target.execute("PRAGMA journal_mode=DELETE")
        finally:
            target.close()
    finally:
        source.close()
    try:
        check = verify(part, src)
    except BackupError:
        part.unlink(missing_ok=True)
        raise
    part.replace(dest)
    return dest, check


def verify(copy: Path, live: Path | None = None) -> dict:
    """Open a copy read-only and check it: SQLite's integrity check, every table readable, and (given the live
    database) the same tables and at least as many applications and users. Raises BackupError if it fails."""
    try:
        con = sqlite3.connect(f"file:{copy.as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as e:
        raise BackupError(f"The copy can't be opened: {e}") from e
    try:
        result = con.execute("PRAGMA integrity_check").fetchone()
        if not result or result[0] != "ok":
            raise BackupError(f"The copy failed SQLite's integrity check: {result[0] if result else 'no answer'}")
        rows = _table_rows(con)
    except sqlite3.Error as e:
        raise BackupError(f"The copy can't be read: {e}") from e
    finally:
        con.close()
    if live is not None and live.is_file():
        lcon = sqlite3.connect(live, timeout=30)  # read only; a plain connection works while the app has it open
        try:
            live_rows = _table_rows(lcon)
        finally:
            lcon.close()
        missing = sorted(set(live_rows) - set(rows))
        if missing:
            raise BackupError(f"The copy lacks tables: {', '.join(missing)}")
        for table in ("users", "applications"):
            if rows.get(table, 0) < live_rows.get(table, 0):
                raise BackupError(f"The copy has fewer {table} ({rows.get(table, 0)}) than the database "
                                  f"({live_rows.get(table, 0)})")
    return {"tables": len(rows), "rows": rows, "bytes": copy.stat().st_size}


def _table_rows(con: sqlite3.Connection) -> dict[str, int]:
    names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return {n: con.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def describe(check: dict) -> str:
    rows = check["rows"]
    return (f"{check['tables']} tables, {rows.get('applications', 0)} applications, "
            f"{rows.get('job_postings', 0)} job postings, {check['bytes'] / 1_000_000:.1f} MB")


def copy_aside(label: str, now: datetime | None = None) -> Path | None:
    """A checked copy made before a risky change (label "upgrade", "rotation"), named jobtracker-before-<label>-*.db;
    the newest UPGRADE_KEEP of each label are kept."""
    src = sqlite_file(get_settings().database_url)
    if src is None or not src.is_file():
        return None
    now = now or datetime.now()
    where = folder()
    prefix = f"jobtracker-before-{label}-"
    dest, _ = _copy(src, where / f"{prefix}{now:%Y%m%d-%H%M%S}.db")
    for old in sorted(where.glob(prefix + "*.db"))[:-UPGRADE_KEEP]:
        old.unlink(missing_ok=True)
    return dest


def copy_before_upgrade(now: datetime | None = None) -> Path | None:
    """A checked copy made just before a database upgrade (app/migrate.py)."""
    return copy_aside("upgrade", now)


def status() -> dict:
    """The newest automatic copy, whether the mirror has it, and the last restore check, for Settings."""
    from .check_restore import last_result

    copies = automatic_copies()
    target = mirror_folder()
    if not copies:
        return {"enabled": sqlite_file(get_settings().database_url) is not None and get_settings().backup_keep > 0,
                "newest": None, "count": 0, "mirror": str(target) if target else None, "mirrored": False,
                "restore": last_result()}
    newest = copies[-1]
    return {
        "restore": last_result(),
        "enabled": True,
        "newest": {"name": newest.name, "at": datetime.fromtimestamp(newest.stat().st_mtime).isoformat(timespec="seconds"),
                   "bytes": newest.stat().st_size},
        "count": len(copies),
        "mirror": str(target) if target else None,
        "mirrored": bool(target and (target / newest.name).exists()),
    }


def main(argv: list[str] | None = None) -> int:
    """python -m app.backup [--verify]: check every copy in data/backups (and the mirror), or make one now."""
    import sys

    args = sys.argv[1:] if argv is None else argv
    if "--verify" in args:
        found = automatic_copies() + sorted(folder().glob("jobtracker-before-*.db"))
        if (m := mirror_folder()) is not None:
            found += automatic_copies(m)
        bad = 0
        for f in found:
            try:
                print(f"ok    {f}  ({describe(verify(f))})")
            except BackupError as e:
                bad += 1
                print(f"BAD   {f}  {e}")
        print(f"{len(found) - bad} of {len(found)} copies are good." if found else "No copies yet.")
        return 1 if bad else 0
    made = backup_if_due(force=True)
    print(f"Made {made}" if made else "Nothing to copy (not a SQLite database file, or backups are off).")
    return 0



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


if __name__ == "__main__":
    raise SystemExit(main())
