"""Migrations: a new database and an old one both end up exactly like the models, safely."""

import os
import sqlite3

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect, text

from app import backup, migrate
from app.config import get_settings
from app.db import Base, make_engine


def _diff(eng) -> list:
    with eng.connect() as c:
        return compare_metadata(MigrationContext.configure(c, opts={"compare_type": True}), Base.metadata)


def _revision(eng) -> str | None:
    with eng.connect() as c:
        return migrate.current_revision(c)


def test_a_new_database_gets_every_migration_and_matches_the_models(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'new.db'}")
    applied = migrate.run_migrations(eng)
    assert applied[0] == migrate.BASELINE and applied[-1] == migrate.head_revision()
    assert _diff(eng) == []
    # the use_alter key between resume_versions and applications (0004 adds it where 0001 couldn't)
    assert any(k["constrained_columns"] == ["application_id"] for k in inspect(eng).get_foreign_keys("resume_versions"))
    assert migrate.run_migrations(eng) == []  # nothing left to do the second time
    assert not list((get_settings().data_path / "backups").glob("jobtracker-before-upgrade-*"))  # nothing to save


def test_a_database_from_before_migrations_is_completed_marked_and_upgraded(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    monkeypatch.setattr(get_settings(), "database_url", f"sqlite:///{path}")
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    eng = make_engine(f"sqlite:///{path}")
    migrate._baseline_metadata().create_all(eng)  # the schema as the old version left it, with no version record
    with eng.begin() as c:
        c.execute(text("ALTER TABLE users DROP COLUMN token_version"))  # and one column older still
        c.execute(text("DROP TABLE push_subscriptions"))  # and a table it never got
        c.execute(text("INSERT INTO users (email, name, password_hash, created_at) VALUES ('a@b.co', 'A', 'x', '2026-11-01')"))
    applied = migrate.run_migrations(eng)
    assert applied and applied[-1] == migrate.head_revision() and migrate.BASELINE not in applied
    assert _revision(eng) == migrate.head_revision()
    assert _diff(eng) == []
    with eng.connect() as c:
        assert c.execute(text("SELECT email, token_version FROM users")).one() == ("a@b.co", 0)
    copies = list((tmp_path / "data" / "backups").glob("jobtracker-before-upgrade-*.db"))
    assert len(copies) == 1  # the database was copied before the upgrade
    with sqlite3.connect(copies[0]) as c:
        assert c.execute("SELECT email FROM users").fetchall() == [("a@b.co",)]


def test_an_upgrade_from_an_earlier_migration_keeps_data_and_copies_first(tmp_path, monkeypatch):
    from alembic import command

    path = tmp_path / "jobtracker.db"
    monkeypatch.setattr(get_settings(), "database_url", f"sqlite:///{path}")
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    eng = make_engine(f"sqlite:///{path}")
    migrate._apply(eng, migrate._config(), lambda cfg: command.upgrade(cfg, migrate.BASELINE))
    with eng.begin() as c:
        c.execute(text("INSERT INTO users (id, email, name, password_hash, token_version, created_at) "
                       "VALUES (1, 'a@b.co', 'A', 'x', 0, '2026-11-01')"))
        c.execute(text("INSERT INTO applications (user_id, company, role, role_type, status, created_at, updated_at) "
                       "VALUES (1, 'Adobe', 'SDE', 'sde', 'applied', '2026-11-02', '2026-11-02')"))
    applied = migrate.run_migrations(eng)
    assert applied == migrate._pending(migrate.ScriptDirectory.from_config(migrate._config()), migrate.BASELINE)
    assert "alerts" in inspect(eng).get_table_names()
    with eng.connect() as c:
        assert c.execute(text("SELECT company, ghost_snooze_until FROM applications")).one() == ("Adobe", None)
    assert len(list((tmp_path / "data" / "backups").glob("jobtracker-before-upgrade-*.db"))) == 1


def test_copying_a_table_during_an_upgrade_doesnt_cascade_deletes(tmp_path):
    """SQLite changes a column by copying the table and dropping the old one; with foreign keys on, the drop would
    delete every application of every user. Migrations run with them off."""
    eng = make_engine(f"sqlite:///{tmp_path / 'fk.db'}")
    migrate.run_migrations(eng)
    with eng.begin() as c:
        c.execute(text("INSERT INTO users (id, email, name, password_hash, token_version, created_at) "
                       "VALUES (1, 'a@b.co', 'A', 'x', 0, '2026-11-01')"))
        c.execute(text("INSERT INTO applications (user_id, company, role, role_type, status, created_at, updated_at) "
                       "VALUES (1, 'Adobe', 'SDE', 'sde', 'applied', '2026-11-02', '2026-11-02')"))

    def recreate_users(cfg):  # what Alembic's batch mode does to change a column of users
        conn = cfg.attributes["connection"]
        ddl = conn.execute(text("SELECT sql FROM sqlite_master WHERE name = 'users'")).scalar()
        conn.execute(text(ddl.replace("CREATE TABLE users", "CREATE TABLE users_copy", 1)))
        conn.execute(text("INSERT INTO users_copy SELECT * FROM users"))
        conn.execute(text("DROP TABLE users"))
        conn.execute(text("ALTER TABLE users_copy RENAME TO users"))

    migrate._apply(eng, migrate._config(), recreate_users)
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM applications")).scalar() == 1
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1  # back on afterwards


def test_file_databases_use_a_write_ahead_log(tmp_path):
    eng = make_engine(f"sqlite:///{tmp_path / 'wal.db'}")
    with eng.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert c.execute(text("PRAGMA foreign_keys")).scalar() == 1
    mem = make_engine("sqlite://")
    with mem.connect() as c:
        assert c.execute(text("PRAGMA journal_mode")).scalar() == "memory"


def test_backups_of_a_wal_database_are_single_checked_files(tmp_path, monkeypatch):
    path = tmp_path / "jobtracker.db"
    monkeypatch.setattr(get_settings(), "database_url", f"sqlite:///{path}")
    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path / "data"))
    eng = make_engine(f"sqlite:///{path}")
    migrate.run_migrations(eng)
    with eng.begin() as c:
        c.execute(text("INSERT INTO users (id, email, name, password_hash, token_version, created_at) "
                       "VALUES (1, 'a@b.co', 'A', 'x', 0, '2026-11-01')"))
    made = backup.backup_if_due()
    with sqlite3.connect(made) as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert c.execute("SELECT count(*) FROM users").fetchone()[0] == 1
    assert backup.verify(made, path)["rows"]["users"] == 1


# ------------------------------------------------------------------ the same on Postgres (TEST_DATABASE_URL)
PG = os.environ.get("TEST_DATABASE_URL", "")
on_postgres = pytest.mark.skipif(not PG.startswith("postgresql"), reason="needs TEST_DATABASE_URL, a Postgres test database")


def _empty(eng) -> None:
    """Start from nothing, whichever way the tables were made (their constraint names can differ)."""
    with eng.begin() as c:
        c.exec_driver_sql("DROP SCHEMA public CASCADE")
        c.exec_driver_sql("CREATE SCHEMA public")


@on_postgres
def test_on_postgres_the_migrations_build_exactly_the_models():
    eng = make_engine(PG)
    _empty(eng)
    try:
        applied = migrate.run_migrations(eng)
        assert applied[0] == migrate.BASELINE and applied[-1] == migrate.head_revision()
        assert _diff(eng) == []
        assert any(k["constrained_columns"] == ["application_id"]
                   for k in inspect(eng).get_foreign_keys("resume_versions"))
        assert migrate.run_migrations(eng) == []
    finally:
        _empty(eng)
        eng.dispose()


@on_postgres
def test_on_postgres_an_upgrade_from_an_earlier_migration_keeps_data():
    from alembic import command

    eng = make_engine(PG)
    _empty(eng)
    try:
        migrate._apply(eng, migrate._config(), lambda cfg: command.upgrade(cfg, migrate.BASELINE))
        with eng.begin() as c:
            c.execute(text("INSERT INTO users (id, email, name, password_hash, token_version, created_at) "
                           "VALUES (1, 'a@b.co', 'A', 'x', 0, '2026-11-01')"))
            c.execute(text("INSERT INTO applications (user_id, company, role, role_type, status, created_at, "
                           "updated_at) VALUES (1, 'Adobe', 'SDE', 'sde', 'applied', '2026-11-02', '2026-11-02')"))
        assert migrate.run_migrations(eng)[-1] == migrate.head_revision()
        with eng.connect() as c:
            assert c.execute(text("SELECT company, ghost_snooze_until FROM applications")).one() == ("Adobe", None)
        assert _diff(eng) == []
    finally:
        _empty(eng)
        eng.dispose()
