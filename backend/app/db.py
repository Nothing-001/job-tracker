import enum
import sqlite3
import threading
from collections.abc import Generator
from pathlib import Path
from typing import Any
from weakref import WeakKeyDictionary

from sqlalchemy import JSON, Engine, Enum, Float, Text, create_engine, event, make_url
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    # What a column is, from its annotation in models.py (Mapped[str], Mapped[dict | None]...).
    type_annotation_map = {str: Text, float: Float, dict: JSON, list: JSON, list[str]: JSON,
                           enum.Enum: Enum(enum.Enum, native_enum=False)}


_watchers: WeakKeyDictionary[Engine, sqlite3.Connection] = WeakKeyDictionary()
_watching = threading.Lock()


def last_change(engine: Engine) -> int | None:
    """A number that's another one after every write to the database, by this app or any other program. None where nothing tells
    (Postgres). SQLite doesn't tell a connection of its own writes, so this one never writes."""
    file = engine.url.database if engine.dialect.name == "sqlite" else None
    if not file or file == ":memory:":
        return None
    with _watching:
        if engine not in _watchers:
            _watchers[engine] = sqlite3.connect(f"{Path(file).absolute().as_uri()}?mode=ro", uri=True, check_same_thread=False)
        return _watchers[engine].execute("PRAGMA data_version").fetchall()[0][0]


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

        @event.listens_for(eng, "engine_disposed")
        def _stop_watching(engine: Engine):
            if watcher := _watchers.pop(engine, None):
                watcher.close()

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
