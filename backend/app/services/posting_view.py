"""A posting as the website shows it: with its score for your settings, where it came from, and the pay, experience and
"not seen for N days" notes on its row."""

from collections.abc import Iterable
from datetime import date, datetime

from pydantic import BaseModel

from ..job_pages import host_of
from ..models import JobPosting
from ..user_settings import Preferences
from .filters import last_day, listed_on, origin_of, posted_on, unproven_form, unverified_days
from .fit import graduates, in_words, stated_years, years_named
from .matching import ai_verdict, display_score, not_for_you, place_penalty
from .originals import can_look
from .pay import Pay, Source, amount_of, rests_on, whose_estimate
from .source_labels import source_label


class PayShown(BaseModel):
    """What a job pays, in the words of its row (services/pay.py)."""

    words: str  # "₹8–12 LPA"
    estimate: str | None  # whose estimate it is, "AI est."; None when somebody states it
    note: str  # where it's from
    rests_on: str  # the same as a sentence, for the details; empty where the posting says it, or you do
    source: Source


def _pay_shown(pay: Pay | None) -> PayShown | None:
    if pay is None:
        return None
    return PayShown(words=amount_of(pay), estimate=whose_estimate(pay), note=pay.note, rests_on=rests_on(pay), source=pay.source)


class OtherListing(BaseModel):
    """The same job on another site (same.py)."""

    id: int
    title: str
    location: str | None
    url: str | None
    site: str  # "shine.com"
    pay: PayShown | None = None  # what it says the job pays, if it does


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
    pay: PayShown | None = None
    status: str
    application_id: int | None
    score: float
    experience_years: int | None = None  # years of experience the description asks for, when it says
    # False when description is only its opening (lists send that); GET /api/jobs/{id} has the whole text.
    description_full: bool = True
    graduates: str | None = None  # who it's for, when it says: "2026 graduates", "graduates up to 2027"
    deadline: str | None = None  # until when it takes applications, when it says: "apply by 26 Dec", "applications closed 9 Dec"
    # Why it isn't one for you (matching.not_for_you): the AI doesn't review it, because its score would be capped anyway.
    not_for_you: str | None = None
    label: int | None = None  # your rating on the Rate tab: 2 good, 1 maybe, 0 no
    semantic_sim: float | None = None  # how close its meaning is to your resume (-1..1), when measured
    # When the job was taken down: closed_by "check" (a check saw it go) or "you" (marked closed); see closing.py.
    closed_at: datetime | None = None
    closed_by: str | None = None
    seen_at: datetime | None = None  # when a check last found it listed
    unverified_days: int = 0  # days since a check last confirmed it was open (0 to a few when its site is being read)
    outside_cities: bool = False  # tracking all of India: it's in a place that isn't one of your cities (scored lower)
    # A job from an alert email or a page that only lists it: the same job on the company's own site, which checks follow.
    twin_url: str | None = None
    listed_on: str | None = None  # the site of that page: "freshershunt.in"
    can_find_own: bool = False  # the company's own posting isn't known, and that page may be read to find it (originals.py)
    same_text: int | None = None  # that site shows this very text for so many companies: it's made from a template
    said_gone: bool = False  # its own site answered "not found": it's closed once that's the answer again on another day
    unproven_form: bool = False  # it leads to a form that anybody can make, and only a listing says that it's the company's
    also_listed: list[OtherListing] = []  # this is one card for them all


_COMPUTED = {"score", "pay", "source_label", "source_link", "origin", "experience_years", "graduates", "deadline", "not_for_you",
             "description_full", "unverified_days", "outside_cities", "listed_on", "can_find_own", "said_gone", "unproven_form", "also_listed"}
PREVIEW_CHARS = 700  # a list row shows a few lines; the full description loads when you open it


def _listing_out(p: JobPosting) -> OtherListing:
    return OtherListing(id=p.id, title=p.title, location=p.location, url=p.url, site=host_of(p.url) or source_label(p.source)[0],
                        pay=_pay_shown(p.pay) if p.pay and p.pay.source in ("posting", "listing") else None)


def posting_out(p: JobPosting, prefs: Preferences, preview: bool = False, copies: Iterable[JobPosting] = ()) -> PostingOut:
    """A posting as the UI shows it, scored for your settings (matching.display_score), with the job's other listings (same.copies_of).
    preview sends only the description's opening, which keeps the list small on a phone."""
    label, link = source_label(p.source)
    ai, gaps = ai_verdict(p, prefs)
    fields = {f: getattr(p, f) for f in PostingOut.model_fields if f not in _COMPUTED}
    fields.update(ai_score=ai, ai_gaps=gaps, posted_at=posted_on(p))
    desc, full = p.description, True
    if preview and desc and len(desc) > PREVIEW_CHARS:
        cut = desc.rfind(" ", 0, PREVIEW_CHARS)
        desc, full = desc[: cut if cut > PREVIEW_CHARS // 2 else PREVIEW_CHARS].rstrip() + "…", False
    fields["description"] = desc
    asked, day = years_named(p), last_day(p)
    return PostingOut(
        **fields,
        score=display_score(p, prefs),
        pay=_pay_shown(p.pay),
        outside_cities=place_penalty(p, prefs) > 0,
        source_label=label,
        source_link=link,
        origin=origin_of(p.source),
        experience_years=stated_years(p.description),
        graduates=graduates(*asked) if asked else None,
        deadline=f"{'apply by' if day >= date.today() else 'applications closed'} {in_words(day)}" if day else None,
        not_for_you=not_for_you(p, prefs),
        description_full=full,
        unverified_days=unverified_days(p),
        listed_on=listed_on(p),
        can_find_own=can_look(p),
        said_gone=bool(p.gone) and p.closed_at is None,
        unproven_form=unproven_form(p),
        also_listed=[_listing_out(x) for x in copies],
    )
