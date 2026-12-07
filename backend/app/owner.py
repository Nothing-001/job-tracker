"""The installation owner: the account whose laptop this runs on.

Features that act on the host machine or use a personal login are limited to it: AI over a personal Claude
Code login (Anthropic doesn't allow routing other people's requests through a Free/Pro/Max plan), LaTeX
compilation (LaTeX can read local files) and browser autofill (it opens a browser on this machine).
"""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .models import User


def get_owner(db: Session) -> User | None:
    s = get_settings()
    email = (s.owner_email or s.claude_code_owner_email or "").strip().lower()
    if email:
        return db.scalar(select(User).where(User.email == email))
    return db.scalar(select(User).order_by(User.id).limit(1))


def is_owner(db: Session, user: User) -> bool:
    owner = get_owner(db)
    return owner is not None and owner.id == user.id


def require_owner(db: Session, user: User, feature: str) -> None:
    if not is_owner(db, user):
        raise HTTPException(
            403, f"{feature} runs on the computer hosting this app, so it's only available to its owner account."
        )
