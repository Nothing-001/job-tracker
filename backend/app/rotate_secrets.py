"""Replace the app's secrets without losing Gmail, and without them ever being shown.

  JWT_SECRET            signs sign-ins. A new one signs everyone out: each device signs in again.
  TOKEN_ENCRYPTION_KEY  encrypts the Gmail tokens in the database. They're decrypted with the old key and
                        encrypted again with the new one, so Gmail stays connected.
  GOOGLE_CLIENT_SECRET  optional: paste the new one you made in Google Cloud Console (it isn't echoed).

Run it with the app stopped: "Rotate secrets.cmd" in the scripts folder stops Job Tracker, runs this, and starts it
again. The database is copied to data/backups first (jobtracker-before-rotation-*.db). From backend, with the venv:

    .venv\\Scripts\\python -m app.rotate_secrets

With --first-time it makes backend/.env on a new computer instead, and touches nothing that's there (Install Job Tracker.cmd).
"""

from __future__ import annotations

import getpass
import os
import secrets
import sys
import urllib.request
from collections.abc import Callable
from pathlib import Path

from cryptography.fernet import InvalidToken, MultiFernet

from .commands import asked

ENV = Path(__file__).resolve().parents[1] / ".env"
HEALTH = "http://127.0.0.1:8000/api/health"


def first_time(env: Path = ENV) -> bool:
    """On a new computer: backend/.env, made from the example with a secret of its own. One that's there is never touched."""
    text = env.with_name(".env.example").read_text(encoding="utf-8")
    try:
        with env.open("x", encoding="utf-8") as f:
            f.write(set_env_values(text, {"JWT_SECRET": secrets.token_urlsafe(48)}))
    except FileExistsError:
        return False
    return True


def app_running() -> bool:
    try:
        with urllib.request.urlopen(HEALTH, timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def set_env_values(text: str, values: dict[str, str]) -> str:
    """The .env text with these keys set: an existing KEY=… line is replaced where it is, a missing key is added at
    the end. Comments, order and line endings are kept."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.replace("\r\n", "\n").split("\n")
    done = set()
    for i, line in enumerate(lines):
        stripped = line.lstrip("﻿").strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip().removeprefix("export ").strip()
        if key in values:
            lines[i] = f"{key}={values[key]}"
            done.add(key)
    missing = [k for k in values if k not in done]
    if missing:
        while lines and lines[-1] == "":
            lines.pop()
        lines += ["", "# Replaced by app/rotate_secrets.py"] + [f"{k}={values[k]}" for k in missing] + [""]
    return newline.join(lines)


def reencrypt(factory: Callable, old: MultiFernet, new: MultiFernet) -> tuple[int, int]:
    """Gmail tokens: decrypt with the old key, encrypt with the new. Returns (moved, unreadable)."""
    from .models import GmailAccount

    moved = unreadable = 0
    with factory() as db:
        for acct in db.query(GmailAccount).all():
            for field in ("access_token_enc", "refresh_token_enc"):
                value = getattr(acct, field)
                if not value:
                    continue
                try:
                    plain = old.decrypt(value.encode())
                except InvalidToken:
                    unreadable += 1  # already unreadable: that inbox shows "Reconnect", as before
                    continue
                setattr(acct, field, new.encrypt(plain).decode())
                moved += 1
        db.commit()
    return moved, unreadable


def rotate(env: Path, factory: Callable, old: MultiFernet, google_secret: str | None = None,
           make: Callable[[], str] = lambda: secrets.token_urlsafe(48)) -> dict:
    """Write new secrets into `env` and move the Gmail tokens to the new key. Returns what changed (no secrets)."""
    from .crypto import _key

    text = env.read_text(encoding="utf-8-sig") if env.is_file() else ""
    new_jwt, new_key = make(), make()
    values = {"JWT_SECRET": new_jwt, "TOKEN_ENCRYPTION_KEY": new_key}
    if google_secret:
        values["GOOGLE_CLIENT_SECRET"] = google_secret
    staged = env.with_name(env.name + ".new")
    staged.write_text(set_env_values(text, values), encoding="utf-8")  # ready before the database changes
    try:
        moved, unreadable = reencrypt(factory, old, MultiFernet([_key(new_key)]))
    except Exception:
        staged.unlink(missing_ok=True)
        raise
    os.replace(staged, env)
    return {"tokens_moved": moved, "tokens_unreadable": unreadable, "google": bool(google_secret)}


def main(argv: list[str] | None = None) -> int:
    if asked(__doc__, "--first-time", argv=argv).first_time:
        print("Made backend\\.env, for your settings and keys." if first_time() else "backend\\.env is there already, and stays as it is.")
        return 0
    if app_running():
        print("Job Tracker is running. Stop it first (Stop Job Tracker.cmd), or use Rotate secrets.cmd in the scripts folder.")
        return 1
    from . import backup
    from .crypto import _fernet
    from .db import SessionLocal

    copy = backup.copy_aside("rotation")
    print(f"Copied the database to {copy}" if copy else "No database file to copy (not SQLite?); continuing.")
    print("Paste a new Google client secret if you made one in Google Cloud Console (Clients, your client, Add secret).")
    google = getpass.getpass("New Google client secret (it won't show; press Enter to keep the current one): ").strip()
    result = rotate(ENV, SessionLocal, _fernet(), google or None)
    print()
    print("Done:")
    print("  New JWT_SECRET: every device signs in again.")
    print(f"  New TOKEN_ENCRYPTION_KEY: {result['tokens_moved']} Gmail tokens re-encrypted, so Gmail stays connected"
          + (f" ({result['tokens_unreadable']} were already unreadable: reconnect those inboxes)." if result["tokens_unreadable"] else "."))
    if result["google"]:
        print("  New GOOGLE_CLIENT_SECRET saved. Now delete the old secret in Google Cloud Console.")
    else:
        print("  Google client secret unchanged.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
