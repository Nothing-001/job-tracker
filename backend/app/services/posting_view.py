"""A posting as the website shows it: with its score for your settings, where it came from, and the pay, experience and
"not seen for N days" notes on its row."""

from datetime import datetime

from pydantic import BaseModel

from ..models import JobPosting
from ..user_settings import Preferences
from .filters import origin_of, unverified_days
from .fit import over_level, stated_years
from .matching import ai_verdict, display_score, place_penalty
from .source_labels import source_label


class PostingOut(BaseModel):
    id: int
    source: str
    source_label: str
    source_link: str | None
    origin: str  # "company" (its own careers site), "alerts" (a job-alert email) or "boards" (a job board or feed)
    url: str | None
    title: str
    company: str
    location: str | None
    description: str | None
    posted_at: datetime | None
    fetched_at: datetime
    keyword_score: float
    ai_score: int | None
    ai_summary: str | None
    ai_reasons: list
    ai_gaps: list
    # Pay range: {min, max, currency, period, source: posting|adzuna|ai, confidence, note}; None when unknown.
    pay: dict | None = None
    status: str
    application_id: int | None
    score: float
    experience_years: int | None = None  # years of experience the description asks for, when it says
    # False when description is only its opening (lists send that); GET /api/jobs/{id} has the whole text.
    description_full: bool = True
    # It asks for more experience than your level: the AI doesn't review it (its score would be capped anyway).
    over_level: bool = False
    label: int | None = None  # your rating on the Rate tab: 2 good, 1 maybe, 0 no
    semantic_sim: float | None = None  # how close its meaning is to your resume (-1..1), when measured
    # When the job was taken down: closed_by "check" (a check saw it go) or "you" (marked closed); see closing.py.
    closed_at: datetime | None = None
    closed_by: str | None = None
    seen_at: datetime | None = None  # when a check last found it listed
    unverified_days: int = 0  # days since a check last confirmed it was open (0 to a few when its site is being read)
    outside_cities: bool = False  # tracking all of India: it's in a place that isn't one of your cities (scored lower)
    twin_url: str | None = None  # a job from an alert email: the same job on the company's own site, which checks follow


_COMPUTED = {"score", "source_label", "source_link", "origin", "experience_years", "over_level", "description_full",
             "unverified_days", "outside_cities"}
PREVIEW_CHARS = 700  # a list row shows a few lines; the full description loads when you open it


def posting_out(p: JobPosting, prefs: Preferences, preview: bool = False) -> PostingOut:
    """A posting as the UI shows it, scored for your settings (matching.display_score). preview sends only the
    description's opening, which keeps the list small on a phone."""
    label, link = source_label(p.source)
    ai, gaps = ai_verdict(p, prefs.level)
    fields = {f: getattr(p, f) for f in PostingOut.model_fields if f not in _COMPUTED}
    fields.update(ai_score=ai, ai_gaps=gaps)
    desc, full = p.description, True
    if preview and desc and len(desc) > PREVIEW_CHARS:
        cut = desc.rfind(" ", 0, PREVIEW_CHARS)
        desc, full = desc[: cut if cut > PREVIEW_CHARS // 2 else PREVIEW_CHARS].rstrip() + "…", False
    fields["description"] = desc
    years = stated_years(p.description)
    return PostingOut(
        **fields,
        score=display_score(p, prefs),
        outside_cities=place_penalty(p, prefs) > 0,
        source_label=label,
        source_link=link,
        origin=origin_of(p.source),
        experience_years=years,
        over_level=over_level(years, prefs.level),
        description_full=full,
        unverified_days=unverified_days(p),
    )
