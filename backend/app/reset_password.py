"""Forgot your email or password? Run this on the computer the app runs on (or double-click "Reset password" in the
project folder). It shows the accounts in your database and lets you choose a new password for one of them.

    .venv\\Scripts\\python -m app.reset_password

It works only from this computer, with access to the app's database, which is the proof that the account is
yours. Every signed-in browser is signed out, so you sign in again with the new password.
"""

import getpass
import sys
from collections.abc import Callable

from sqlalchemy import select

from .db import SessionLocal
from .models import User
from .schemas import MAX_PASSWORD_BYTES
from .security import hash_password

MIN_LENGTH = 8


def _password_problem(pw: str) -> str | None:
    if len(pw) < MIN_LENGTH:
        return f"Use at least {MIN_LENGTH} characters."
    if len(pw.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return f"Use at most {MAX_PASSWORD_BYTES} bytes."
    return None


def run(ask: Callable[[str], str] = input, ask_secret: Callable[[str], str] = getpass.getpass,
        say: Callable[[str], None] = print) -> int:
    with SessionLocal() as db:
        users = db.scalars(select(User).order_by(User.id)).all()
        if not users:
            say("There are no accounts yet. Open the app and create one.")
            return 1
        say("Accounts in this Job Tracker:")
        for n, u in enumerate(users, 1):
            say(f"  {n}. {u.email}  ({u.name})")
        user = users[0]
        if len(users) > 1:
            choice = ask(f"Which account? Type its number (1-{len(users)}): ").strip()
            if not choice.isdigit() or not 1 <= int(choice) <= len(users):
                say("No account chosen; nothing was changed.")
                return 1
            user = users[int(choice) - 1]
        say(f"\nChoosing a new password for {user.email}. (Typing doesn't show on screen.)")
        for _ in range(3):
            pw = ask_secret("New password: ")
            problem = _password_problem(pw)
            if problem:
                say(problem)
                continue
            if ask_secret("Type it again: ") != pw:
                say("The two didn't match. Try again.")
                continue
            user.password_hash = hash_password(pw)
            user.token_version = (user.token_version or 0) + 1  # sign out every browser
            db.commit()
            say(f"\nDone. Sign in at http://localhost:8000 with {user.email} and your new password.")
            return 0
        say("Nothing was changed. Run it again when you're ready.")
        return 1


if __name__ == "__main__":
    sys.exit(run())
