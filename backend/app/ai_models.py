"""Validation for AI output before it is stored or shown.

The schemas in prompts.py ask the model for this shape; these models make sure that's what we keep. Lists
default to empty and scores are clamped, so a slightly off response still renders. A response missing its
core content (the tailored resume, the letter, the answer, the pitch) is rejected instead.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Out(BaseModel):
    model_config = ConfigDict(extra="ignore")


def _clamp(v: object) -> int:
    try:
        n = int(round(float(v)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, n))


Severity = Literal["high", "medium", "low"]


class Issue(_Out):
    severity: Severity = "medium"
    section: str = ""
    problem: str
    fix: str = ""


class Rewrite(_Out):
    original: str = ""
    rewritten: str
    why: str = ""


class ReviewOut(_Out):
    overall_score: int = 0
    summary: str = ""
    strengths: list[str] = []
    issues: list[Issue] = []
    bullet_rewrites: list[Rewrite] = []
    missing_sections: list[str] = []
    ats_notes: list[str] = []

    _score = field_validator("overall_score", mode="before")(lambda v: _clamp(v))


class Change(_Out):
    section: str = ""
    change: str
    reason: str = ""


class TailorOut(_Out):
    tailored_resume: str = Field(min_length=1)
    match_score_before: int = 0
    match_score_after: int = 0
    matched_keywords: list[str] = []
    missing_keywords: list[str] = []
    changes: list[Change] = []
    gaps: list[str] = []
    placeholders: list[str] = []

    _scores = field_validator("match_score_before", "match_score_after", mode="before")(lambda v: _clamp(v))


class CoverOut(_Out):
    subject: str = ""
    body: str = Field(min_length=1)


class AnswerOut(_Out):
    answer: str = Field(min_length=1)
    notes: str = ""


class FocusTopic(_Out):
    topic: str
    why: str = ""
    priority: Severity = "medium"


class LikelyQuestion(_Out):
    round_type: str = "other"
    question: str
    what_they_look_for: str = ""


class DeepDive(_Out):
    project: str = ""
    question: str
    answer_hint: str = ""


class Behavioral(_Out):
    question: str
    story_hint: str = ""


class PrepOut(_Out):
    pitch: str = Field(min_length=1)
    focus_topics: list[FocusTopic] = []
    likely_questions: list[LikelyQuestion] = []
    project_deep_dive: list[DeepDive] = []
    behavioral: list[Behavioral] = []
    questions_to_ask: list[str] = []


# ---------------------------------------------------------------- email sync
EmailCategory = Literal[
    "application_received", "oa_invite", "interview_invite", "rejection", "offer", "job_alert", "recruiter", "other"
]


class EmailItem(_Out):
    id: str
    category: EmailCategory = "other"
    company: str = ""
    role: str = ""
    event_time: str = ""
    deadline: str = ""
    link: str = ""
    summary: str = ""


class AlertPosting(_Out):
    email_id: str = ""
    title: str
    company: str = ""
    location: str = ""
    url: str = ""


class EmailBatchOut(_Out):
    emails: list[EmailItem] = []
    postings: list[AlertPosting] = []


# ---------------------------------------------------------------- discovery
class PayFields(_Out):
    """The AI's pay estimate (prompts.PAY fields); services/pay.from_ai turns it into a checked range."""

    pay_min: float | None = None
    pay_max: float | None = None
    pay_currency: str = ""
    pay_period: str = ""  # year | month | none
    pay_confidence: str = ""  # low | medium
    pay_basis: str = ""


class MatchItem(PayFields):
    id: str
    score: int = 0
    summary: str = ""
    reasons: list[str] = []
    gaps: list[str] = []

    _s = field_validator("score", mode="before")(lambda v: _clamp(v))


class MatchOut(_Out):
    jobs: list[MatchItem] = []


class JDOut(_Out):
    title: str = ""
    company: str = ""
    location: str = ""
    description: str = ""


# ---------------------------------------------------------------- outreach
class OutreachOut(_Out):
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)
