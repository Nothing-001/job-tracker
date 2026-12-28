from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from .models import Outcome, RoleType, RoundType, Status


def normalise_topics(v: list[str]) -> list[str]:
    """Lower-case, trim and de-duplicate topic tags so analytics group them correctly."""
    return list(dict.fromkeys(t for raw in v if (t := raw.strip().lower())))


def http_url(v: str | None) -> str | None:
    """Only http(s) links are stored: they're rendered as clickable <a href>, so `javascript:` must not get in."""
    if v is None or not v.strip():
        return None
    v = v.strip()
    if not v.lower().startswith(("http://", "https://")):
        raise ValueError("must start with http:// or https://")
    return v


Link = Annotated[str | None, AfterValidator(http_url)]
Topics = Annotated[list[str], AfterValidator(normalise_topics)]
Name = Annotated[str, Field(min_length=1, max_length=200)]


class ORM(BaseModel):
    """What the API sends back: rows as they are stored. Limits on what may be typed belong to the ...In and ...Update
    models only. Checked again here, one row that breaks a limit would turn its whole list into an error."""

    model_config = ConfigDict(from_attributes=True)


# ---------- auth ----------
class UserCreate(BaseModel):
    email: EmailStr
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    password: str = Field(max_length=200)  # security.password_problem has the rules


class UserOut(ORM):
    id: int
    email: str
    name: str


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


# ---------- resumes ----------
class ResumeFields(BaseModel):
    name: str
    description: str | None = None
    link: str | None = None
    content: str | None = None


class ResumeIn(ResumeFields):
    name: str = Field(min_length=1, max_length=120)
    link: Link = None


class ResumeOut(ORM, ResumeFields):
    id: int
    parent_id: int | None = None
    application_id: int | None = None
    review: dict | None = None
    pdf_path: str | None = None  # a PDF you attached; without one, it's made from the text when it's needed
    pdf_name: str
    created_at: datetime


# ---------- rounds ----------
class RoundBase(BaseModel):
    round_type: RoundType
    title: str | None = None
    scheduled_at: datetime | None = None
    outcome: Outcome = Outcome.pending
    struggled_topics: Topics = []
    questions: str | None = None
    notes: str | None = None


class RoundIn(RoundBase):
    pass


class RoundUpdate(RoundBase):
    """Only the fields you send change (`exclude_unset`), so the defaults here are never stored."""

    round_type: RoundType = RoundType.other


class RoundOut(ORM, RoundBase):
    id: int
    application_id: int


class RoundWithApp(RoundOut):
    company: str
    role: str


# ---------- applications ----------
class ApplicationBase(BaseModel):
    company: str
    role: str
    role_type: RoleType = RoleType.sde
    location: str | None = None
    source: str | None = None
    job_url: str | None = None
    status: Status = Status.wishlist
    resume_version_id: int | None = None
    applied_on: date | None = None
    deadline: date | None = None
    follow_up_on: date | None = None
    notes: str | None = None
    jd_text: str | None = None


class ApplicationIn(ApplicationBase):
    company: Name
    role: Name
    location: str | None = Field(default=None, max_length=120)
    source: str | None = Field(default=None, max_length=60)
    job_url: Link = Field(default=None, max_length=1000)


class ApplicationUpdate(ApplicationIn):
    """Only the fields you send change (`exclude_unset`), so the defaults here are never stored."""

    company: Name = ""
    role: Name = ""


class EventOut(ORM):
    id: int
    kind: str
    detail: str
    created_at: datetime


class ApplicationOut(ORM, ApplicationBase):
    id: int
    created_at: datetime
    updated_at: datetime
    resume_name: str | None = None
    round_count: int = 0
    ghost_snooze_until: date | None = None  # "Not yet" on the no-reply prompt, until this day


class ApplicationDetail(ApplicationOut):
    rounds: list[RoundOut]
    events: list[EventOut]
    unproven_form: bool = False  # its link opens a form that anybody can make, and only a listing says that it's the company's
    filling: bool = False  # the window that fills in its form is open, on this computer


# ---------- analytics ----------
class RateRow(BaseModel):
    key: str
    applied: int
    shortlisted: int
    offers: int
    shortlist_rate: float


class RoundTypeRow(BaseModel):
    round_type: str
    cleared: int
    failed: int
    pending: int


class TopicRow(BaseModel):
    topic: str
    count: int
    failed_count: int


class Analytics(BaseModel):
    total: int
    by_status: dict[str, int]
    funnel: dict[str, int]
    by_role_type: list[RateRow]
    by_resume: list[RateRow]
    by_source: list[RateRow]
    rounds_by_type: list[RoundTypeRow]
    top_struggled_topics: list[TopicRow]


# ---------- outreach ----------
class Suggestion(BaseModel):
    kind: str
    application_id: int
    company: str
    role: str
    reason: str
    contact_id: int | None
    contact_name: str | None


# ---------- AI ----------
class AIStatus(BaseModel):
    provider: str
    available: bool
    detail: str
    usage: str = ""  # today's AI requests since the app started, e.g. "4 AI requests, about 21k tokens (match 2, …)"


class ReviewRequest(BaseModel):
    target_role_type: RoleType | None = None
    jd_text: str | None = None


class TailorRequest(BaseModel):
    resume_id: int
    use_for_application: bool = True


class CoverLetterRequest(BaseModel):
    resume_id: int | None = None
    tone: str = Field(default="professional", max_length=60)
    max_words: int = Field(default=250, ge=80, le=600)


class AnswerRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    resume_id: int | None = None
    max_words: int = Field(default=150, ge=20, le=500)


class PrepRequest(BaseModel):
    resume_id: int | None = None


class AIOutputOut(ORM):
    id: int
    application_id: int
    kind: str
    input: dict
    output: dict
    created_at: datetime


class TailorResult(BaseModel):
    resume: ResumeOut
    output: AIOutputOut
