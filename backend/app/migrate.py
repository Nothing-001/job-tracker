"""Database schema changes, with Alembic.

Every change to the tables is a numbered migration in app/migrations/versions; 0001 is the schema as it was when
migrations started. On start, run_migrations() brings the database up to the newest one, first copying the
database into data/backups when there's anything to apply, so an upgrade that goes wrong can be undone.

To make a new migration after changing models.py (from backend, with the venv):

    .venv\\Scripts\\python -m alembic revision --autogenerate -m "what changed" --rev-id 0008

Then read the file it writes: autogenerate can't tell a rename from a drop plus an add, and data changes have to
be written by hand.
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError

from . import backup

log = logging.getLogger("uvicorn.error")


def _config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    return cfg


def current_revision(conn: Connection) -> str | None:
    return MigrationContext.configure(conn).get_current_revision()


def _pending(script: ScriptDirectory, current: str | None) -> list[str]:
    """Migrations between `current` and the newest, oldest first."""
    revs = script.iterate_revisions(script.get_current_head(), current or "base")
    return [r.revision for r in reversed(list(revs))]


def _apply(engine: Engine, cfg: Config, action) -> None:
    with engine.connect() as conn:
        sqlite = conn.dialect.name == "sqlite"
        if sqlite:
            # SQLite changes a column by copying its table and dropping the old one. With foreign keys on, that
            # drop would delete every row that points at the table (ON DELETE CASCADE), so keys are off meanwhile.
            # (The setting only takes effect outside a transaction, hence the commits around it.)
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            conn.commit()
        try:
            with conn.begin():
                cfg.attributes["connection"] = conn
                action(cfg)
            if sqlite:
                broken: list = []
                try:
                    broken = list(conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall())
                except DBAPIError as e:  # a table's keys no longer fit together: report it, the upgrade is done
                    broken = [str(e.orig)]
                conn.commit()
                if broken:
                    log.error("After the database upgrade, references between tables don't all hold: %s", broken[:5])
        finally:
            cfg.attributes.pop("connection", None)
            if sqlite:
                conn.rollback()
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
                conn.commit()


def run_migrations(engine: Engine, copy_first: bool = True) -> list[str]:
    """Bring the database up to the newest migration. Returns the migrations applied, oldest first.

    copy_first saves a checked copy of the app's database before upgrading it; the restore check turns it off,
    since the database it upgrades is itself a throwaway copy."""
    cfg = _config()
    with engine.connect() as conn:
        current = current_revision(conn)
    todo = _pending(ScriptDirectory.from_config(cfg), current)
    if not todo:
        return []
    if current is not None and copy_first:
        copy = backup.copy_aside("upgrade")
        if copy:
            log.info("Copied the database to %s before upgrading it", copy)
    _apply(engine, cfg, lambda c: command.upgrade(c, "head"))
    log.info("Database upgraded: applied migration%s %s", "" if len(todo) == 1 else "s", ", ".join(todo))
    return todo
