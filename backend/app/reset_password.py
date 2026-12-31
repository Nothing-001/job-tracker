"""Forgot your email or password? Run this on the computer the app runs on (or double-click "Reset password" in the
scripts folder). It shows the accounts in your database and lets you choose a new password for one of them.

    .venv\\Scripts\\python -m app.reset_password

It works only from this computer, with access to the app's database, which is the proof that the account is
yours. Every signed-in browser is signed out, so you sign in again with the new password.
"""

import getpass
import sys
from collections.abc import Callable

from sqlalchemy import select

from .commands import asked
from .db import SessionLocal
from .models import User
from .security import hash_password, password_problem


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
            problem = password_problem(pw, user.email)
            if problem:
                say(f"That password {problem}.")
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
    asked(__doc__)
    sys.exit(run())
