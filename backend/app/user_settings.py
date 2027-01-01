"""Per-user applicant profile, answer bank and job-search preferences (stored as JSON on UserSettings)."""

import re
from datetime import date, datetime
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, Field, PrivateAttr, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .models import User, UserSettings
from .schemas import http_url
from .services.catalog import BY_ID as CATALOG_IDS
from .services.catalog import DEFAULT_IDS
from .services.sources import parse_source

Short = Field(default="", max_length=300)
Page = Annotated[str, AfterValidator(lambda v: http_url(v) or "")]


def valid_zone(name: str) -> bool:
    """An IANA time zone name like Asia/Kolkata (refused names never reach ZoneInfo's file lookup)."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+\-]*(/[A-Za-z0-9_+\-]+)*", name) or len(name) > 64:
        return False
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def _zone(name: str) -> str:
    name = name.strip()
    if name and not valid_zone(name):
        raise ValueError(f"Unknown time zone: {name}")
    return name


Zone = Annotated[str, AfterValidator(_zone)]  # "" = this computer's
Day = Annotated[str, AfterValidator(lambda v: v and date.fromisoformat(v).isoformat())]  # "2005-03-04", or ""


class Profile(BaseModel):
    """What application forms ask for, and used to fill them. The AI gets `about`, and for an email that it drafts your name, college,
    degree, phone and LinkedIn (outreach.write). The rest it never sees (tests/test_settings.py)."""

    first_name: str = Short
    last_name: str = Short
    email: str = Short
    phone: str = Short
    street: str = Short
    city: str = Short
    state: str = Short
    postal_code: str = Field(default="", max_length=20)
    country: str = Field(default="India", max_length=100)
    citizenship: str = Field(default="", max_length=100)  # a country
    # These two go only into a form that insists on them.
    gender: Literal["", "Male", "Female", "Other"] = ""
    birth_date: Day = ""
    linkedin_url: Page = Short
    github_url: Page = Short
    portfolio_url: Page = Short
    college: str = Short
    degree: str = Short
    major: str = Short
    graduation_year: str = Field(default="", max_length=10)
    cgpa: str = Field(default="", max_length=20)
    current_company: str = Short
    current_title: str = Short
    experience_years: str = Field(default="", max_length=20)
    notice_period: str = Short
    current_ctc: str = Short
    expected_ctc: str = Short
    # Yes/no questions are only answered when you've set these; unset means "leave it for me".
    work_authorized: bool | None = None
    needs_sponsorship: bool | None = None
    willing_to_relocate: bool | None = None
    how_heard: str = Short
    # What's true about you beyond your resume: projects, skills, results, what to leave out. The AI reads it with the
    # resume when it tailors, reviews, writes letters and answers, or prepares you for an interview (prompts.candidate).
    about: str = Field(default="", max_length=20_000)


class Answer(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=4000)


class Answers(BaseModel):
    items: list[Answer] = Field(default_factory=list, max_length=200)


def _clean_list(values: list[str], max_items: int = 20, max_len: int = 80) -> list[str]:
    out: list[str] = []
    for v in values:
        v = " ".join(v.split())[:max_len]
        if v and v.lower() not in (o.lower() for o in out):
            out.append(v)
    return out[:max_items]


class Preferences(BaseModel):
    roles: list[str] = Field(default_factory=lambda: ["software engineer", "machine learning engineer", "data scientist"])
    locations: list[str] = Field(default_factory=lambda: ["India"])
    remote_ok: bool = True
    level: Literal["intern", "fresher", "junior", "any"] = "fresher"
    hide_over_level: bool = True  # leave out jobs whose description asks for more experience than the level (fit.over_level)
    hide_internships: bool = False  # leave out internships, unless the level is "intern"
    exclude_keywords: list[str] = Field(default_factory=list)
    max_age_days: int = Field(default=45, ge=1, le=365)  # hide ads older than this (filters.filter_reason)
    # Two lowest pays, in lakhs of rupees a year; 0 = any. A job that's certain to pay less than you'd accept gets next to no score
    # (matching.capped). And Discover opens without the ones that pay less than its slider starts at, by an estimate as well.
    least_pay: float = Field(default=6, ge=0, le=200)
    min_pay: int = Field(default=0, ge=0, le=30)  # the slider goes no further
    # Employers from the built-in list (services/catalog.py), by id.
    companies: list[str] = Field(default_factory=lambda: list(DEFAULT_IDS))
    # Other careers sites: pasted links or 'platform:name' tokens, stored as tokens like 'lever:cred'.
    career_sites: list[str] = Field(default_factory=list)
    use_adzuna: bool = True
    use_jooble: bool = True
    use_jsearch: bool = True
    use_serpapi: bool = True
    use_himalayas: bool = True
    use_hn: bool = True
    use_apify: bool = True  # still needs APIFY_TOKEN
    use_remoteok: bool = True  # this and the next three only when remote roles are allowed
    use_jobicy: bool = True
    use_wwr: bool = True
    use_arbeitnow: bool = True
    rss_feeds: list[str] = Field(default_factory=list)
    min_score: int = Field(default=50, ge=0, le=100)
    ai_per_run: int = Field(default=12, ge=0, le=40)
    auto_discover: bool = True
    # How postings without an AI review are scored and ranked (services/ranking.py): by keywords, keywords plus
    # meaning, or a model learned from your own ratings and actions.
    ranker: Literal["keywords", "meaning", "learned"] = "keywords"
    # Notifications and reminders
    notify_matches: bool = True  # new strong matches after a scheduled check
    notify_alerts: bool = True  # something stopped working (services/alerts.py)
    notify_digest: bool = True  # the morning summary of the day's interviews, deadlines and follow-ups
    notify_alert_setup: bool = True  # a daily nudge until the job alerts are set up (alert_setup.py)
    digest_hour: int = Field(default=8, ge=0, le=23)
    time_zone: Zone = Field(default="", max_length=64)  # where you are, for the morning summary
    ghost_after_days: int = Field(default=28, ge=0, le=180)  # suggest "ghosted" after this long with no reply; 0 = off
    _graduates_in: int | None = PrivateAttr(None)  # from Your details (preferences_of): some jobs are for other years only

    @property
    def graduates_in(self) -> int | None:
        return self._graduates_in

    @field_validator("roles", "locations", "exclude_keywords")
    @classmethod
    def _lists(cls, v: list[str]) -> list[str]:
        return _clean_list(v)

    @field_validator("companies")
    @classmethod
    def _companies(cls, v: list[str]) -> list[str]:
        # Unknown ids are dropped quietly: the built-in list changes between versions.
        return list(dict.fromkeys(c for c in v if isinstance(c, str) and c in CATALOG_IDS))

    @field_validator("career_sites")
    @classmethod
    def _sites(cls, v: list[str]) -> list[str]:
        # parse_source's ValueError becomes a readable validation message
        return list(dict.fromkeys(parse_source(s) for s in _clean_list(v, max_items=150, max_len=300)))

    @field_validator("rss_feeds")
    @classmethod
    def _feeds(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(url for u in _clean_list(v, max_items=20, max_len=500) if (url := http_url(u))))


def get_user_settings(db: Session, user: User) -> UserSettings:
    us = db.get(UserSettings, user.id)
    if us is None:
        # A new account's first page fires several requests at once, and each may try to create this row: the
        # one that loses the race uses the row the other made.
        try:
            with db.begin_nested():
                us = UserSettings(user_id=user.id, profile={}, answers=[], preferences={})
                db.add(us)
        except IntegrityError:
            us = db.get(UserSettings, user.id, populate_existing=True)
            if us is None:
                raise
    return us


def profile_of(db: Session, user: User) -> Profile:
    data = dict(get_user_settings(db, user).profile or {})
    if not data.get("email"):
        data["email"] = user.email
    if not data.get("first_name") and user.name:
        first, _, last = user.name.partition(" ")
        data.setdefault("first_name", first)
        data.setdefault("last_name", last)
    return Profile.model_validate(data)


def answers_of(db: Session, user: User) -> list[Answer]:
    return Answers.model_validate({"items": get_user_settings(db, user).answers or []}).items


def zone_of(prefs: Preferences, fallback: str | None = None):
    """The time zone for your reminders: your setting, else `fallback` (the calendar's), else this computer's."""
    name = prefs.time_zone or fallback
    return ZoneInfo(name) if name else datetime.now().astimezone().tzinfo


def preferences_of(db: Session, user: User) -> Preferences:
    settings = get_user_settings(db, user)
    prefs = Preferences.model_validate(settings.preferences or {})
    year = re.search(r"20\d\d", str((settings.profile or {}).get("graduation_year") or ""))
    prefs._graduates_in = int(year[0]) if year else None
    return prefs
