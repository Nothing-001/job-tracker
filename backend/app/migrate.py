"""Minimal in-place schema upgrade.

create_all() creates missing tables but never changes existing ones, so a database made by an earlier version
would lack newer columns. This adds any missing column (all of which are nullable or have a server default).
Foreign-key constraints on such added columns are not created; a fresh database gets them via create_all().
Some new columns also need existing rows filled in once (DATA_STEPS), which happens right after they're added.
"""

import logging

from sqlalchemy import inspect, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from .db import Base

log = logging.getLogger("uvicorn.error")


def upgrade_schema(engine: Engine) -> list[str]:
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())
    prep = engine.dialect.identifier_preparer
    added: list[str] = []
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                ddl = f"ALTER TABLE {prep.quote(table.name)} ADD COLUMN {prep.quote(col.name)} {col.type.compile(dialect=engine.dialect)}"
                if col.server_default is not None:
                    default = getattr(col.server_default, "arg", None)
                    default = getattr(default, "text", default)
                    ddl += f" DEFAULT {default}"
                elif not col.nullable:
                    raise RuntimeError(f"Can't add NOT NULL column {table.name}.{col.name} without a default")
                conn.execute(text(ddl))
                added.append(f"{table.name}.{col.name}")
    if added:
        log.info("Database upgraded: added %s", ", ".join(added))
    for col in added:
        if col in DATA_STEPS:
            DATA_STEPS[col](engine)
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
