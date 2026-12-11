"""How Alembic reaches the database: the app's own models and engine.

The app passes in its connection when it applies migrations on start (app/migrate.py); from the command line
(`python -m alembic ...`) the app's engine is used, so DATABASE_URL in backend/.env decides which database.
"""

from alembic import context

from app import models  # noqa: F401  (registers every table on Base.metadata)
from app.db import Base

config = context.config
target_metadata = Base.metadata


def _run(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # SQLite can't change or drop a column in place: "batch" mode copies the table instead.
        render_as_batch=connection.dialect.name == "sqlite",
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Migrations here run against a database, not as an SQL script.")

shared = config.attributes.get("connection")
if shared is not None:
    _run(shared)
else:
    from app.db import engine

    with engine.connect() as conn:
        _run(conn)
