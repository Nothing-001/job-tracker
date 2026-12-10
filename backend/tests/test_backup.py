"""The daily database copy: complete, only when due, and it only ever deletes its own old copies."""

import os
import sqlite3
import time
from datetime import datetime, timedelta

import pytest

from app import backup
from app.config import get_settings


@pytest.fixture
def live_db(tmp_path, monkeypatch):
    db = tmp_path / "jobtracker.db"
    with sqlite3.connect(db) as c:
        c.execute("create table applications (id integer primary key, company text)")
        c.executemany("insert into applications (company) values (?)", [("Adobe",), ("NVIDIA",)])
    c.close()
    s = get_settings()
    monkeypatch.setattr(s, "database_url", f"sqlite:///{db}")
    monkeypatch.setattr(s, "data_dir", str(tmp_path / "data"))
    monkeypatch.setattr(s, "backup_hours", 24)
    monkeypatch.setattr(s, "backup_keep", 3)
    return db


def _age(path, hours):
    t = time.time() - hours * 3600
    os.utime(path, (t, t))


def test_copies_the_whole_database_once_a_day(live_db):
    first = backup.backup_if_due()
    assert first is not None and first.name.startswith("jobtracker-auto-")
    with sqlite3.connect(first) as c:
        assert [r[0] for r in c.execute("select company from applications order by id")] == ["Adobe", "NVIDIA"]
    c.close()
    assert backup.backup_if_due() is None  # not due again for a day
    _age(first, 25)
    assert backup.backup_if_due() is not None


def test_keeps_the_newest_copies_and_never_touches_hand_made_ones(live_db):
    where = backup.folder()
    where.mkdir(parents=True)
    manual = where / "jobtracker-before-setup-20261123-121559.db"
    manual.write_bytes(b"mine")
    start = datetime(2026, 12, 1, 9, 0)
    for day in range(5):
        when = start + timedelta(days=day)
        made = backup.backup_if_due(now=when)
        assert made is not None
        os.utime(made, (when.timestamp(), when.timestamp()))  # file times match the pretend dates
    names = [p.name for p in backup.automatic_copies()]
    assert names == ["jobtracker-auto-20261203-090000.db", "jobtracker-auto-20261204-090000.db",
                     "jobtracker-auto-20261205-090000.db"]
    assert manual.read_bytes() == b"mine"
    assert not list(where.glob("*.part"))


def test_nothing_to_copy_for_postgres_or_in_memory(monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "data_dir", str(tmp_path / "data"))
    for url in ("sqlite://", "postgresql+psycopg://jt@localhost/jobtracker"):
        monkeypatch.setattr(s, "database_url", url)
        assert backup.backup_if_due() is None
    assert not (tmp_path / "data" / "backups").exists()


def test_the_newest_copy_is_mirrored_off_the_laptop(live_db, tmp_path, monkeypatch):
    s = get_settings()
    cloud = tmp_path / "OneDrive"
    cloud.mkdir()
    monkeypatch.setenv("OneDrive", str(cloud))
    monkeypatch.setattr(s, "backup_mirror_dir", "auto")
    made = backup.backup_if_due()
    mirrored = backup.mirror_latest()
    assert mirrored == cloud / "Job Tracker backups" / made.name
    assert mirrored.read_bytes() == made.read_bytes()
    assert backup.mirror_latest() is None  # already there

    start = (datetime.now() + timedelta(days=1, hours=1)).replace(microsecond=0)  # a day after the first copy
    days = [start + timedelta(days=d) for d in range(4)]  # four more days: the mirror keeps the newest 3
    for when in days:
        newer = backup.backup_if_due(now=when)
        assert newer is not None
        os.utime(newer, (when.timestamp(), when.timestamp()))
        assert backup.mirror_latest() is not None
    assert [p.name for p in backup.automatic_copies(cloud / "Job Tracker backups")] == [
        f"jobtracker-auto-{d:%Y%m%d-%H%M%S}.db" for d in days[1:]]


def test_no_mirror_without_onedrive_or_when_turned_off(live_db, monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.delenv("OneDrive", raising=False)
    monkeypatch.delenv("OneDriveConsumer", raising=False)
    monkeypatch.setattr(s, "backup_mirror_dir", "auto")
    backup.backup_if_due()
    assert backup.mirror_latest() is None
    monkeypatch.setenv("OneDrive", str(tmp_path))
    monkeypatch.setattr(s, "backup_mirror_dir", "")
    assert backup.mirror_latest() is None
    monkeypatch.setattr(s, "backup_mirror_dir", str(tmp_path / "elsewhere"))
    assert backup.mirror_latest() == tmp_path / "elsewhere" / backup.automatic_copies()[-1].name
