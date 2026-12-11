"""Database schema changes, with Alembic.

Every change to the tables is a numbered migration in app/migrations/versions; 0001 is the schema as it was when
migrations started. On start, run_migrations() brings the database up to the newest one, first copying the
database into data/backups when there's anything to apply, so an upgrade that goes wrong can be undone.

A database made before migrations existed has no record of its version. It is completed the old way first
(upgrade_schema below adds any missing column, and DATA_STEPS fill them in), then marked as being at 0001.

To make a new migration after changing models.py (from backend, with the venv):

    .venv\\Scripts\\python -m alembic revision --autogenerate -m "what changed" --rev-id 0004

Then read the file it writes: autogenerate can't tell a rename from a drop plus an add, and data changes have to
be written by hand.
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import MetaData, create_engine, inspect, select, text, update
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from . import backup

log = logging.getLogger("uvicorn.error")
BASELINE = "0001"


def _config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    return cfg


def head_revision() -> str | None:
    return ScriptDirectory.from_config(_config()).get_current_head()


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
    script = ScriptDirectory.from_config(cfg)
    tables = set(inspect(engine).get_table_names())
    if "alembic_version" not in tables and "users" in tables:
        added = upgrade_schema(engine)  # a database from before migrations: complete it the old way first
        _apply(engine, cfg, lambda c: command.stamp(c, BASELINE))
        log.info("Database marked as being at migration %s%s", BASELINE,
                 f" (after adding {', '.join(added)})" if added else "")
    with engine.connect() as conn:
        current = current_revision(conn)
    todo = _pending(script, current)
    if not todo:
        return []
    if current is not None and copy_first:
        copy = backup.copy_before_upgrade()
        if copy:
            log.info("Copied the database to %s before upgrading it", copy)
    _apply(engine, cfg, lambda c: command.upgrade(c, "head"))
    log.info("Database upgraded: applied migration%s %s", "" if len(todo) == 1 else "s", ", ".join(todo))
    return todo


# ------------------------------------------------------------------ before migrations
def _baseline_metadata() -> MetaData:
    """The tables exactly as migration 0001 makes them, read back from a scratch in-memory database."""
    scratch = create_engine("sqlite://")
    cfg = _config()
    with scratch.begin() as conn:
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, BASELINE)
    md = MetaData()
    md.reflect(scratch)
    md.remove(md.tables["alembic_version"])
    scratch.dispose()
    return md


def upgrade_schema(engine: Engine) -> list[str]:
    """Complete a database made before migrations so it matches migration 0001: create any missing table and
    add any missing column (all such columns are nullable or have a default), then fill in DATA_STEPS.

    Columns from later migrations are left to those migrations. Foreign keys on added columns aren't created."""
    base = _baseline_metadata()
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    prep = engine.dialect.identifier_preparer
    added: list[str] = []
    with engine.begin() as conn:
        missing = [t for t in base.tables.values() if t.name not in existing_tables]
        if missing:
            base.create_all(conn, tables=missing)
            added += [t.name for t in missing]
        for table in base.tables.values():
            if table.name not in existing_tables:
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = (f"ALTER TABLE {prep.quote(table.name)} ADD COLUMN {prep.quote(col.name)} "
                       f"{col.type.compile(dialect=engine.dialect)}")
                if col.server_default is not None:
                    default = getattr(col.server_default, "arg", None)
                    default = getattr(default, "text", default)
                    ddl += (" NOT NULL" if not col.nullable else "") + f" DEFAULT {default}"
                elif not col.nullable:
                    raise RuntimeError(f"Can't add NOT NULL column {table.name}.{col.name} without a default")
                conn.execute(text(ddl))
                added.append(f"{table.name}.{col.name}")
    if added:
        log.info("Database completed: added %s", ", ".join(added))
    for name in added:
        if name in DATA_STEPS:
            DATA_STEPS[name](engine)
    return added


def _read_stated_pay(engine: Engine) -> None:
    """Postings stored before pay was tracked: read the pay their descriptions state (once)."""
    from .models import JobPosting
    from .services.pay import parse_pay

    with Session(engine) as db:
        rows = db.execute(select(JobPosting.id, JobPosting.description).where(JobPosting.description.is_not(None)))
        found = [{"id": pid, "pay": pay.as_dict()} for pid, desc in rows if (pay := parse_pay(desc))]
        if found:
            db.execute(update(JobPosting), found)
            db.commit()
            log.info("Read the stated pay of %d stored job postings", len(found))


DATA_STEPS = {"job_postings.pay": _read_stated_pay}
