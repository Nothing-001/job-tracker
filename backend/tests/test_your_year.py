"""A graduate programme opens in September for next summer's graduates and stays up for months. So an ad for it isn't too old for someone
who graduates in the year it names; every other ad is, after the days set in Settings. (What the company's own site still has is
never too old: test_old_ads.py.)"""

from datetime import timedelta
from functools import partial

import pytest

from app.models import JobPosting, utcnow
from app.services.filters import filter_reason, posting_visible
from app.services.sources import RawPosting
from app.user_settings import Preferences

LONG_AGO = utcnow() - timedelta(days=107)


def _prefs(year=2027, **kw):
    prefs = Preferences(**{"locations": ["Noida", "India"], "max_age_days": 45, **kw})
    prefs._graduates_in = year
    return prefs


def _raw(title="Engineer", description=None, location="Hyderabad, India", source="serpapi"):
    return RawPosting(source, title, "Acme", location, url="https://freshersdunia.in/acme", description=description, posted_at=LONG_AGO)


@pytest.mark.parametrize(("title", "text"), [
    ("2027 Campus Hire_Engineer_SW", None),
    ("Software Developer, 2027 Leadership Development Program", None),
    ("Graduate Engineer", "Open to the 2026 and 2027 batches."),
])
def test_a_programme_for_your_year_is_kept_however_long_ago_it_opened(title, text):
    assert filter_reason(_raw(title, text), _prefs(), company=True) is None
    assert filter_reason(_raw(title, text), _prefs(2025), company=True) == "age"  # not your year
    assert filter_reason(_raw(title, text), _prefs(None), company=True) == "age"  # or the app doesn't know it


def test_any_other_ad_is_too_old_after_the_days_you_set():
    assert filter_reason(_raw(), _prefs(), company=True) == "age"
    assert filter_reason(_raw(description="Our 2027 roadmap is ambitious."), _prefs(), company=True) == "age"
    assert filter_reason(_raw(), _prefs(max_age_days=120), company=True) is None


def test_a_programme_must_still_fit_the_rest_of_your_search():
    assert filter_reason(_raw("2027 Campus Hire_Engineer_SW", location="Austin, TX"), _prefs(), company=True) == "location"
    assert filter_reason(_raw("2027 Campus Hire_Finance"), _prefs(), company=True) == "department"


def test_only_an_ad_that_fits_but_for_its_date_has_its_text_made():
    """A check is shown tens of thousands of openings, and making a text out of a job's HTML is most of its work. A company's own list needs none."""
    made = []
    old = [_raw(title, partial(lambda t: made.append(t) or "For the 2027 batch.", title), place, source)
           for title, place, source in (("Engineer", "Austin, TX", "hn"), ("Sales Manager", "Noida, India", "hn"), ("Engineer", "Noida, India", "hn"),
                                        ("Developer", "Noida, India", "eightfold:acme.com"))]
    assert [filter_reason(raw, _prefs(), company=True) for raw in old] == ["location", "level", None, None] and made == ["Engineer"]


def test_a_stored_programme_stays_on_your_list_while_checks_still_find_it():
    job = JobPosting(source="serpapi", url="https://freshersdunia.in/acme", title="2027 Campus Hire_Engineer_SW", company="Acme", location="Noida, India",
                     posted_at=LONG_AGO, fetched_at=LONG_AGO, seen_at=utcnow())
    assert posting_visible(job, _prefs())
    job.seen_at = utcnow() - timedelta(days=12)
    assert not posting_visible(job, _prefs())  # no check has confirmed it lately
