"""Rehearse a restore: open a copy of the newest backup with the app, the way a restore would, and check it works.

A backup is only as good as a restore from it. This copies the newest daily backup (the one also mirrored to
OneDrive) into a temporary folder, never touching your database or the backups themselves, and does what starting
the app on it would do: applies any newer migrations, then opens it with the app's own code. It counts what's in
it, loads every page's data through the API as the owner, and checks that the Gmail tokens in it can be decrypted
with the current key. (After Rotate secrets, copies made earlier hold tokens under the old key: restoring one
means reconnecting Gmail. That's a warning, not a failure.)

    python -m app.check_restore           check the newest daily copy
    python -m app.check_restore FILE.db   check that copy instead
    python -m app.check_restore --json    the same, as one line of JSON (the weekly background check reads it)

The scheduler runs it once a week in a separate process, so the app's own database connections are never
involved. The result is kept in data/restore-check.json and shown on the Backups card in Settings; a failed check
opens an alert.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, select, text
from sqlalchemy.orm import sessionmaker

from . import backup, migrate
from .config import get_settings
from .db import make_engine
from .textutil import console_safe

RESULT_FILE = "restore-check.json"
EVERY = timedelta(days=7)  # a passed check is repeated weekly
RETRY = timedelta(days=1)  # a failed one daily
COUNTED = (("users", "account"), ("applications", "application"), ("rounds", "round"),
           ("job_postings", "job posting"), ("email_messages", "email"), ("resume_versions", "resume"),
           ("contacts", "contact"))
# The read-only calls behind each page (no call that reaches Google, the AI or a program on the laptop).
PAGES: tuple[tuple[str, str], ...] = (
    ("Pipeline", "/api/applications"),
    ("No-reply prompt", "/api/applications/quiet"),
    ("Upcoming", "/api/rounds"),
    ("Discover", "/api/jobs"),
    ("Discover count", "/api/jobs/count"),
    ("Sources", "/api/jobs/sources"),
    ("Rate", "/api/ranking"),
    ("Inbox", "/api/emails"),
    ("Outreach", "/api/outreach/drafts"),
    ("Contacts", "/api/contacts"),
    ("Analytics", "/api/analytics"),
    ("Resumes", "/api/resumes"),
    ("Settings", "/api/settings"),
    ("Notifications", "/api/notifications"),
    ("Account", "/api/auth/me"),
)


def result_path() -> Path:
    return get_settings().data_path / RESULT_FILE


def last_result() -> dict | None:
    try:
        return json.loads(result_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(report: dict) -> None:
    path = result_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(report, indent=1), encoding="utf-8")
    part.replace(path)


def due(now: datetime | None = None) -> bool:
    """Whether the weekly check should run: never run, a week since it passed, or a day since it failed."""
    last = last_result()
    if not last:
        return True
    try:
        at = datetime.fromisoformat(last["checked_at"])
    except (KeyError, TypeError, ValueError):
        return True
    return (now or datetime.now()) - at >= (EVERY if last.get("ok") else RETRY)


def newest_copy() -> Path | None:
    copies = backup.automatic_copies()
    return copies[-1] if copies else None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _count(con, report: dict) -> dict[str, int]:
    tables = set(inspect(con).get_table_names())
    return {t: int(con.execute(text(f'SELECT COUNT(*) FROM "{t}"')).scalar_one()) for t, _ in COUNTED if t in tables}


def _tokens(factory: sessionmaker, report: dict) -> None:
    from .crypto import decrypt
    from .models import GmailAccount

    with factory() as db:
        for acct in db.scalars(select(GmailAccount)).all():
            sealed = [v for v in (acct.access_token_enc, acct.refresh_token_enc) if v]
            if any(decrypt(v) is None for v in sealed):
                report["warnings"].append(
                    f"{acct.email}'s Gmail sign-in in this copy can't be decrypted with the current key (the copy is "
                    "older than the last Rotate secrets): after restoring it, reconnect that inbox.")
            elif sealed:
                report["gmail_ok"] += 1


@contextmanager
def _app_on(factory: sessionmaker) -> Iterator[Any]:
    """The app, with every request and session using the copy instead of your database."""
    from . import db as db_module
    from .main import app

    def on_the_copy():
        s = factory()
        try:
            yield s
        finally:
            s.close()

    previous = app.dependency_overrides.get(db_module.get_db)
    app.dependency_overrides[db_module.get_db] = on_the_copy
    # Belt and braces: anything that opens a session without the dependency gets the copy too.
    usual = db_module.SessionLocal.kw["bind"]
    db_module.SessionLocal.configure(bind=factory.kw["bind"])
    try:
        yield app
    finally:
        db_module.SessionLocal.configure(bind=usual)
        if previous is None:
            app.dependency_overrides.pop(db_module.get_db, None)
        else:
            app.dependency_overrides[db_module.get_db] = previous


def _pages(factory: sessionmaker, report: dict) -> None:
    """Load each page's data through the real API, as the owner, with every request using the copy."""
    from fastapi.testclient import TestClient

    from .models import Application
    from .owner import get_owner
    from .security import create_access_token

    with factory() as db:
        owner = get_owner(db)
        if owner is None:
            report["warnings"].append("The copy has no account yet, so no page was opened.")
            return
        headers = {"Authorization": f"Bearer {create_access_token(owner)}"}
        first = db.scalar(select(Application.id).where(Application.user_id == owner.id).order_by(Application.id)
                          .limit(1))
    with _app_on(factory) as app:
        client = TestClient(app)  # not entered with "with": the app's start-up (migrations, scheduler) doesn't run
        for label, path in [*PAGES, *([("An application", f"/api/applications/{first}")] if first else [])]:
            report["pages"] += 1
            r = client.get(path, headers=headers)
            if r.status_code == 200:
                report["pages_ok"] += 1
            else:
                report["problems"].append(f"{label} ({path}) answered {r.status_code}: {r.text[:200]}")


def _live(report: dict) -> None:
    """How the copy compares with the database now (read-only; information, not a check)."""
    live = backup.sqlite_file(get_settings().database_url)
    if live is None or not live.is_file():
        return
    try:
        con = sqlite3.connect(f"file:{live.as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            report["live"] = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t, _ in COUNTED
                              if t in names}
        finally:
            con.close()
    except sqlite3.Error:
        pass


def _mirror(copy: Path, report: dict) -> None:
    target = backup.mirror_folder()
    if target is None or copy.parent != backup.folder():
        return
    twin = target / copy.name
    if not twin.is_file():
        report["mirror"] = "missing"
        report["warnings"].append(f"{copy.name} isn't in {target} yet, so no copy of it is off the laptop.")
    elif _sha256(twin) != _sha256(copy):
        report["mirror"] = "different"
        report["warnings"].append(f"The copy in {target} differs from the one here (OneDrive may still be syncing).")
    else:
        report["mirror"] = "same"


def rehearse(copy: Path, *, pages: bool = True) -> dict:
    """Check that `copy` restores into a working app. Never writes to it or to the app's database."""
    made = datetime.fromtimestamp(copy.stat().st_mtime)
    report: dict = {"ok": False, "checked_at": datetime.now().isoformat(timespec="seconds"), "copy": copy.name,
                    "path": str(copy), "made": made.isoformat(timespec="seconds"), "bytes": copy.stat().st_size,
                    "migrations": [], "rows": {}, "pages": 0, "pages_ok": 0, "gmail_ok": 0, "live": {},
                    "mirror": None, "problems": [], "warnings": []}
    with tempfile.TemporaryDirectory(prefix="jobtracker-restore-check-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp) / "jobtracker.db"
        try:
            source = sqlite3.connect(f"file:{copy.as_posix()}?mode=ro", uri=True)
            target = sqlite3.connect(work)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
        except sqlite3.Error as e:
            report["problems"].append(f"The copy can't be read: {e}")
            return report
        engine = make_engine(f"sqlite:///{work.as_posix()}")
        try:
            try:
                report["migrations"] = migrate.run_migrations(engine, copy_first=False)
            except Exception as e:  # noqa: BLE001 - whatever stops the upgrade is the finding
                report["problems"].append(f"The app couldn't bring the copy up to date: {e}")
                return report
            with engine.connect() as con:
                report["rows"] = _count(con, report)
            if not report["rows"].get("users"):
                report["warnings"].append("The copy holds no account.")
            factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
            _tokens(factory, report)
            if pages:
                _pages(factory, report)
        finally:
            engine.dispose()
    _live(report)
    _mirror(copy, report)
    report["ok"] = not report["problems"]
    return report


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def describe(report: dict) -> str:
    lines = []
    if report.get("copy"):
        made = datetime.fromisoformat(report["made"]).strftime("%d %b %Y, %H:%M")
        lines.append(f"Restore check of {report['copy']} (made {made}, {report['bytes'] / 1e6:.1f} MB)")
        if report["migrations"]:
            lines.append(f"  Brought it up to date: migration{'s' if len(report['migrations']) > 1 else ''} "
                         f"{', '.join(report['migrations'])}")
        if report["rows"]:
            lines.append("  In it: " + ", ".join(_plural(report["rows"][t], w) for t, w in COUNTED
                                                  if t in report["rows"]))
        if report["live"]:
            lines.append("  Your database now: " + ", ".join(_plural(report["live"][t], w) for t, w in COUNTED
                                                           if t in report["live"]))
        if report["pages"]:
            lines.append(f"  The app opened {report['pages_ok']} of {report['pages']} pages' data on it, as you")
        if report["gmail_ok"]:
            lines.append(f"  Gmail sign-ins: {report['gmail_ok']} readable with the current key")
        if report["mirror"] == "same":
            lines.append("  OneDrive holds the same copy")
    for w in report["warnings"]:
        lines.append(f"  Note: {w}")
    for p in report["problems"]:
        lines.append(f"  PROBLEM: {p}")
    lines.append("Passed: restoring this copy would bring the app back with what's listed above."
                 if report["ok"] else "Failed: fix the problems above before relying on this backup.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    console_safe()
    args = sys.argv[1:] if argv is None else argv
    files = [a for a in args if not a.startswith("--")]
    copy = Path(files[0]) if files else newest_copy()
    if copy is None or not copy.is_file():
        report = {"ok": False, "checked_at": datetime.now().isoformat(timespec="seconds"), "copy": None,
                  "problems": ["There's no backup to check yet (the first daily copy is made within a few minutes "
                               "of the app starting)." if copy is None else f"{copy} doesn't exist."],
                  "warnings": []}
    else:
        report = rehearse(copy)
    if not files:  # the newest copy: what the Backups card shows
        save(report)
    print(json.dumps(report) if "--json" in args else describe(report), flush=True)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
