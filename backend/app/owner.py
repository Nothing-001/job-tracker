"""The installation owner: the account whose laptop this runs on.

Features that act on the host machine or use a personal login are limited to it: AI over a personal Claude
Code login (Anthropic doesn't allow routing other people's requests through a Free/Pro/Max plan), LaTeX
compilation (LaTeX can read local files) and browser autofill (it opens a browser on this machine).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .errors import NotAllowed
from .llm import LLM
from .models import User

NO_AI_FOR_ACCOUNT = (
    "AI here runs on the app owner's Claude Code login, which is for their personal use only. To enable AI for other "
    "accounts, the owner can add a free backup (GROQ_API_KEY and others in backend/.env) or set "
    "LLM_PROVIDER=anthropic_api."
)


def get_owner(db: Session) -> User | None:
    email = (get_settings().owner_email or "").strip().lower()
    if email:
        return db.scalar(select(User).where(User.email == email))
    return db.scalar(select(User).order_by(User.id).limit(1))


def is_owner(db: Session, user: User) -> bool:
    owner = get_owner(db)
    return owner is not None and owner.id == user.id


def require_owner(db: Session, user: User, feature: str) -> None:
    if not is_owner(db, user):
        raise NotAllowed(f"{feature} runs on the computer hosting this app, so it's only available to its owner account.")


def ai_for(db: Session, user: User, llm: LLM) -> LLM | None:
    """The AI this account's data may go to: only the owner gets a personal Claude login; others get the free backups
    or the Anthropic API, or None when there's neither."""
    return llm.for_owner(is_owner(db, user))


def ai_status(db: Session, user: User, llm: LLM) -> tuple[bool, str]:
    """Whether this account can use the AI right now, and what there is to say about it."""
    mine = ai_for(db, user, llm)
    return mine.status() if mine else (False, NO_AI_FOR_ACCOUNT)


def use_ai(db: Session, user: User, llm: LLM) -> LLM | None:
    """For background work (email sync, job checks): the AI for this account's data, or None to go without."""
    return ai_for(db, user, llm) if ai_status(db, user, llm)[0] else None
