"""Who may see or use what, for the routes: your own rows, and the AI your data may go to.

A row that isn't yours is answered exactly like one that doesn't exist, so nobody can find out which ids are taken.
"""

from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .errors import Invalid, NotAllowed, NotFound
from .llm import LLM, get_llm
from .models import (
    AIOutput,
    Alert,
    Application,
    Contact,
    EmailMessage,
    GmailAccount,
    JobPosting,
    OutboundEmail,
    ResumeVersion,
    Round,
    User,
)
from .owner import NO_AI_FOR_ACCOUNT, ai_for
from .ratelimit import limiter
from .security import get_current_user

# What most routes ask for.
Db = Annotated[Session, Depends(get_db)]
Me = Annotated[User, Depends(get_current_user)]
AnyAI = Annotated[LLM, Depends(get_llm)]  # the AI that's set up: use_ai or ai_for says how much of it your data may go to


# What each kind of row is called when it isn't found. A route can only ask for a kind that's listed here.
NAMES: dict[type, str] = {
    AIOutput: "AI answer",
    Alert: "Alert",
    Application: "Application",
    Contact: "Contact",
    EmailMessage: "Email",
    GmailAccount: "Account",
    JobPosting: "Posting",
    OutboundEmail: "Draft",
    ResumeVersion: "Resume version",
    Round: "Round",
}


def _is_yours(row: Any, user: User) -> bool:
    """Rounds and AI answers have no user of their own: they're their application's."""
    holder = row if hasattr(row, "user_id") else row.application
    return holder.user_id == user.id


def owned[T](db: Session, user: User, model: type[T], ident: int) -> T:
    """Your row with this id, for an id in the address (/api/jobs/12)."""
    name = NAMES[model]
    row = db.get(model, ident)
    if row is None or not _is_yours(row, user):
        raise NotFound(f"{name} not found")
    return row


def referred[T](db: Session, user: User, model: type[T], ident: int, field: str) -> T:
    """Your row that a field of the request points at (application_id in a new draft)."""
    try:
        return owned(db, user, model, ident)
    except NotFound:
        raise Invalid(f"{field} does not belong to you") from None


def require_ai_access(db: Db, user: Me, llm: AnyAI) -> LLM:
    """For something you asked the AI for yourself: the AI your data may go to, counted against your hourly limit."""
    mine = ai_for(db, user, llm)
    if mine is None:
        raise NotAllowed(NO_AI_FOR_ACCOUNT)
    limiter.check(f"ai:{user.id}", get_settings().ai_requests_per_hour, 3600)
    return mine


MyAI = Annotated[LLM, Depends(require_ai_access)]
