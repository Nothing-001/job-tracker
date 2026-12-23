"""What the AI is asked to answer with, and what's kept of it.

`schema` turns a model here into the JSON Schema a request carries, and checking the answer against the same model
makes sure that's what we keep. Lists default to empty and scores are clamped, so a slightly off response still
renders. A response missing its core content (the tailored resume, the letter, the answer, the pitch) is rejected
instead.
"""

from typing import Annotated, Any, Literal, get_args, get_origin

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(extra="ignore")


def schema(answer: type[BaseModel]) -> dict:
    """The JSON Schema of an answer: every field, in order, and nothing else (strict structured-output modes ask for
    that). Limits like 0-100 are left to the check of the answer."""
    fields = answer.model_fields
    shapes = {k: _kind(f.annotation) | dict(f.json_schema_extra or {}) for k, f in fields.items()}  # type: ignore[arg-type]
    return {"type": "object", "properties": shapes, "required": list(fields), "additionalProperties": False}


def _kind(of: Any) -> dict:
    if get_origin(of) is list:
        return {"type": "array", "items": _kind(get_args(of)[0])}
    if get_origin(of) is Literal:
        return {"type": "string", "enum": list(get_args(of))}
    if of == float | None:
        return {"type": ["number", "null"]}
    return schema(of) if issubclass(of, BaseModel) else {"type": {str: "string", int: "integer"}[of]}


def _clamp(v: object) -> int:
    try:
        n = int(round(float(v)))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, n))


Score = Annotated[int, BeforeValidator(_clamp)]  # 0-100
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
    overall_score: Score = 0
    summary: str = ""
    strengths: list[str] = []
    issues: list[Issue] = []
    bullet_rewrites: list[Rewrite] = []
    missing_sections: list[str] = []
    ats_notes: list[str] = []


class Change(_Out):
    section: str = ""
    change: str
    reason: str = ""


class TailorOut(_Out):
    tailored_resume: str = Field(min_length=1)
    match_score_before: Score = 0
    match_score_after: Score = 0
    matched_keywords: list[str] = []
    missing_keywords: list[str] = []
    changes: list[Change] = []
    gaps: list[str] = []
    placeholders: list[str] = []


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
    """The AI's pay estimate; services/pay.from_ai turns it into a checked range. The period and the confidence are
    asked for by name but kept whatever they say: from_ai drops what it doesn't know."""

    pay_min: float | None = None
    pay_max: float | None = None
    pay_currency: str = ""
    pay_period: str = Field("", json_schema_extra={"enum": ["year", "month", "none"]})
    pay_confidence: str = Field("", json_schema_extra={"enum": ["low", "medium"]})
    pay_basis: str = ""


class Fit(_Out):
    id: str
    score: Score = 0
    summary: str = ""
    reasons: list[str] = []
    gaps: list[str] = []


class MatchItem(PayFields, Fit):  # in this order the AI is asked for the fit first, then the pay
    pass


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
