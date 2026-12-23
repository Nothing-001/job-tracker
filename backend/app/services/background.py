"""Work that takes a while, at most one at a time per account: a job check, an AI review, a comparison of AI providers.

It runs for whoever asked (a button, ?wait=true, the scheduler) or in the background (`start`). Either way its progress
is kept here, which is what the website asks for while it runs."""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from ..clock import utcnow
from ..db import must_get
from ..errors import Conflict
from ..models import User

log = logging.getLogger("uvicorn.error")


class Busy(Conflict):
    pass


class Turns:
    def __init__(self) -> None:
        self._locks: dict[int, threading.Lock] = {}
        self._status: dict[int, dict] = {}
        self._threads: dict[int, threading.Thread] = {}

    def status(self, user_id: int) -> dict | None:
        """How the work is going, or how the last one went (state: running, done or error)."""
        now = self._status.get(user_id)
        return dict(now) if now else None

    def running(self, user_id: int) -> bool:
        return (self.status(user_id) or {}).get("state") == "running"

    def tell(self, user_id: int, **news: Any) -> None:
        self._status.setdefault(user_id, {}).update(news)

    def _over(self, user_id: int, **how: Any) -> None:
        self.tell(user_id, finished_at=utcnow().isoformat(), **how)

    def _starting(self, user_id: int) -> None:
        self.tell(user_id, state="running", phase="Starting", done=0, total=0, started_at=utcnow().isoformat(),
                  finished_at=None, result=None, error=None)

    @contextmanager
    def turn(self, user_id: int, name: str) -> Iterator[None]:
        """Take the account's turn for a block of work. Raises Busy when something else has it."""
        lock = self._locks.setdefault(user_id, threading.Lock())
        if not lock.acquire(blocking=False):
            raise Busy("A check is already running.")
        try:
            self._starting(user_id)
            yield
            self._over(user_id, state="done", phase="Done")  # before the turn is given up, so the next one's status stands
        except Exception:
            self._over(user_id, state="error", error=f"The {name} failed unexpectedly (details are in the server log).")
            raise
        finally:
            lock.release()

    def start(self, db: Session, user_id: int, name: str, work: Callable[[Session, User], object]) -> dict | None:
        """Have `work` take its turn in the background, on a database session of its own. Returns the status: when
        something is running already, that one's."""
        if not self.running(user_id):
            self._starting(user_id)  # said right away, before the thread gets going
            own = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
            self._threads[user_id] = threading.Thread(target=self._work, args=(own, user_id, name, work),
                                                      name=f"{name.replace(' ', '-')}-{user_id}", daemon=True)
            self._threads[user_id].start()
        return self.status(user_id)

    def _work(self, own: sessionmaker, user_id: int, name: str, work: Callable[[Session, User], object]) -> None:
        with own() as db:
            try:
                work(db, must_get(db, User, user_id))
            except Busy:
                pass  # whoever has the turn reports on it
            except Exception:
                log.exception("The %s failed for user %s", name, user_id)
                db.rollback()
                self._over(user_id, state="error", error=f"The {name} failed unexpectedly (details are in the server log).")

    def wait(self, user_id: int, timeout: float | None = None) -> None:
        """Until the background work is over (tests)."""
        if t := self._threads.get(user_id):
            t.join(timeout)
