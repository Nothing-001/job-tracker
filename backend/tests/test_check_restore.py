"""The restore check (app/check_restore.py): a copy of a backup opens in the app, without touching anything real."""

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from cryptography.fernet import Fernet
from sqlalchemy import text

from app import backup, check_restore, migrate, scheduler
from app.config import get_settings
from app.crypto import encrypt
from app.db import make_engine
from app.models import Alert, GmailAccount, User

from .conftest import register

pytestmark = pytest.mark.skipif(bool(os.environ.get("TEST_DATABASE_URL")), reason="backups are of SQLite databases")
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture
def live(client, db, session_factory, tmp_path, monkeypatch):
    """This test's database as the app's database (made like a real one, at the newest migration), with an account,
    two applications, a connected inbox and a daily backup of it all."""
    engine = session_factory.kw["bind"]
    migrate._apply(engine, migrate._config(), lambda cfg: command.stamp(cfg, "head"))
    s = get_settings()
    monkeypatch.setattr(s, "database_url", f"sqlite:///{engine.url.database}")
    monkeypatch.setattr(s, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(s, "backup_mirror_dir", str(tmp_path / "OneDrive"))
    h = register(client)
    for company in ("Adobe", "Samsung R&D"):
        assert client.post("/api/applications", json={"company": company, "role": "SDE"}, headers=h).status_code == 201
    user = db.query(User).one()
    db.add(GmailAccount(user_id=user.id, email="kush@gmail.com", refresh_token_enc=encrypt("refresh"),
                        access_token_enc=encrypt("access"), status="ok"))
    db.commit()
    made = backup.backup_if_due(force=True)
    backup.mirror_latest()
    assert made is not None
    return made


def test_the_newest_backup_restores_into_a_working_app(live, db):
    report = check_restore.rehearse(live)
    assert report["ok"], report["problems"]
    assert report["migrations"] == []  # already at the newest migration
    assert report["rows"]["users"] == 1 and report["rows"]["applications"] == 2
    assert report["live"]["applications"] == 2
    assert report["pages"] == len(check_restore.PAGES) + 1 and report["pages_ok"] == report["pages"]
    assert report["gmail_ok"] == 1 and report["mirror"] == "same" and report["warnings"] == []
    assert "Passed" in check_restore.describe(report)
    # the copy and the database are untouched: still no alembic upgrade copies, same file
    assert backup.verify(live)["rows"]["applications"] == 2
    assert not list(backup.folder().glob("jobtracker-before-*"))


def test_an_older_copy_is_brought_up_to_date_on_the_way(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "data_dir", str(tmp_path / "data"))
    old = tmp_path / "old.db"
    eng = make_engine(f"sqlite:///{old}")
    migrate._apply(eng, migrate._config(), lambda cfg: command.upgrade(cfg, migrate.BASELINE))
    with eng.begin() as c:
        c.execute(text("INSERT INTO users (id, email, name, password_hash, token_version, created_at) "
                       "VALUES (1, 'a@b.co', 'A', 'x', 0, '2026-11-01')"))
        c.execute(text("INSERT INTO applications (user_id, company, role, role_type, status, created_at, updated_at) "
                       "VALUES (1, 'Adobe', 'SDE', 'sde', 'applied', '2026-11-02', '2026-11-02')"))
    eng.dispose()
    report = check_restore.rehearse(old)
    assert report["ok"], report["problems"]
    assert report["migrations"] == migrate._pending(migrate.ScriptDirectory.from_config(migrate._config()),
                                                    migrate.BASELINE)
    assert report["rows"]["applications"] == 1 and report["pages_ok"] == report["pages"]
    with make_engine(f"sqlite:///{old}").connect() as c:  # the copy itself wasn't upgraded
        assert migrate.current_revision(c) == migrate.BASELINE


def test_tokens_from_before_a_secrets_rotation_are_a_warning_not_a_failure(live, db):
    acct = db.query(GmailAccount).one()
    acct.refresh_token_enc = Fernet(Fernet.generate_key()).encrypt(b"refresh").decode()  # another key's
    db.commit()
    report = check_restore.rehearse(backup.backup_if_due(force=True))
    assert report["ok"] and report["gmail_ok"] == 0
    assert any("reconnect that inbox" in w for w in report["warnings"])


def test_a_damaged_copy_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all" * 100)
    report = check_restore.rehearse(bad)
    assert not report["ok"] and report["problems"]
    assert "Failed" in check_restore.describe(report)


def test_the_command_saves_its_result_and_says_when_its_due(live, capsys):
    assert check_restore.due()
    assert check_restore.main(["--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["ok"] and printed["copy"] == live.name
    assert check_restore.last_result()["copy"] == live.name and not check_restore.due()
    assert check_restore.due(datetime.now() + timedelta(days=8))
    assert backup.status()["restore"]["ok"]  # what the Backups card shows


def test_with_no_backup_yet_the_command_says_so(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    assert check_restore.main([]) == 1
    assert "no backup to check yet" in capsys.readouterr().out
    assert check_restore.due(datetime.now() + timedelta(days=2))  # a failure is tried again the next day


def test_the_scheduler_runs_it_weekly_in_another_process_and_alerts_on_failure(live, db, monkeypatch):
    calls = []

    class Run:
        def __init__(self, ok):
            self.stdout = json.dumps({"ok": ok, "copy": live.name, "problems": [] if ok else ["Discover answered 500"]})

    outcome = {"ok": False}

    def fake_run(cmd, **kw):
        calls.append(cmd)
        check_restore.save({"ok": outcome["ok"], "checked_at": datetime.now().isoformat(timespec="seconds")})
        return Run(outcome["ok"])

    monkeypatch.setattr(scheduler.subprocess, "run", fake_run)
    owner = db.query(User).one()
    done = {}
    scheduler._restore_check(db, owner, done)
    assert calls[0][1:] == ["-m", "app.check_restore", "--json"] and done["restore_checked"] == 1
    alert = db.query(Alert).filter_by(kind="restore").one()
    assert alert.resolved_at is None and "Discover answered 500" in alert.detail
    scheduler._restore_check(db, owner, done)  # failed today: not again until tomorrow
    assert len(calls) == 1
    outcome["ok"] = True
    monkeypatch.setattr(check_restore, "due", lambda now=None: True)
    scheduler._restore_check(db, owner, done)
    db.refresh(alert)
    assert len(calls) == 2 and alert.resolved_at is not None


def test_the_real_commands_run(live):
    """python -m app.check_restore and python -m app.backup --verify, as the .cmd files run them."""
    env = {**os.environ, "DATABASE_URL": get_settings().database_url, "DATA_DIR": get_settings().data_dir,
           "BACKUP_MIRROR_DIR": get_settings().backup_mirror_dir}
    run = subprocess.run([sys.executable, "-m", "app.check_restore"], cwd=BACKEND, env=env, capture_output=True,
                         text=True, timeout=120, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    assert "Passed" in run.stdout and "2 applications" in run.stdout
    run = subprocess.run([sys.executable, "-m", "app.backup", "--verify"], cwd=BACKEND, env=env,
                         capture_output=True, text=True, timeout=120, check=False)
    assert run.returncode == 0 and "copies are good" in run.stdout, run.stdout + run.stderr
