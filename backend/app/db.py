import enum
from collections.abc import Generator
from typing import Any

from sqlalchemy import JSON, Enum, Float, Text, create_engine, event, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    # What a column is, from its annotation in models.py (Mapped[str], Mapped[dict | None]...).
    type_annotation_map = {str: Text, float: Float, dict: JSON, list: JSON, list[str]: JSON,
                           enum.Enum: Enum(enum.Enum, native_enum=False)}


def make_engine(url: str, **kwargs):
    sqlite = url.startswith("sqlite")
    in_file = sqlite and make_url(url).database not in (None, "", ":memory:")
    if sqlite:
        # timeout: a write waits up to 30 s for another one to finish instead of failing with "database is locked".
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    eng = create_engine(url, pool_pre_ping=True, **kwargs)
    if sqlite:
        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _):
            # SQLite ignores ON DELETE rules unless foreign keys are switched on per connection.
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
            if in_file:
                # Write-ahead log: pages keep reading while a background check or sync writes, and a commit
                # costs one disk sync instead of two. The setting is stored in the file, so this only changes
                # an older database once.
                dbapi_conn.execute("PRAGMA journal_mode=WAL")
                dbapi_conn.execute("PRAGMA synchronous=NORMAL")

    return eng


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def must_get[T](db: Session, model: type[T], ident: Any) -> T:
    """db.get for a row that has to exist (say, the user an inbox belongs to): raises instead of returning None."""
    row = db.get(model, ident)
    if row is None:
        raise LookupError(f"No {model.__name__} with id {ident}")
    return row


def get_db() -> Generator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
