"""The numbers around the pages (services/overview.py)."""

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel

from ..access import AnyAI, Db, Me
from ..models import RoundType
from ..schemas import ORM
from ..services import overview

router = APIRouter(prefix="/api/overview", tags=["overview"])


class Inbox(ORM):
    email: str
    status: str
    last_error: str | None
    last_synced_at: datetime | None


class Sidebar(BaseModel):
    jobs: int  # what Discover opens with (listing.matches)
    outreach: int  # emails worth writing
    alerts: int  # problems that need you
    ai_ready: bool
    ai_detail: str
    gmail_configured: bool
    inboxes: list[Inbox]


class NextRound(BaseModel):
    application_id: int
    company: str
    title: str | None
    round_type: RoundType
    scheduled_at: datetime


class Board(BaseModel):
    matches: int  # what Discover opens with
    updates: int  # emails about your applications in the last 7 days
    next: NextRound | None


class Discover(BaseModel):
    planned: int  # the sources a check reads
    last_checked: datetime | None
    checking: bool
    ai: bool  # the AI can review jobs
    ai_per_run: int
    google: bool  # a job can be looked up on Google
    min_score: float  # where its two sliders start: your settings
    min_pay: float


@router.get("/sidebar", response_model=Sidebar)
def sidebar(db: Db, user: Me, llm: AnyAI):
    return overview.sidebar(db, user, llm)


@router.get("/board", response_model=Board)
def board(db: Db, user: Me):
    return overview.board(db, user)


@router.get("/discover", response_model=Discover)
def discover(db: Db, user: Me, llm: AnyAI):
    return overview.discover(db, user, llm)
