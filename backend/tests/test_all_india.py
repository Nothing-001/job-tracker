"""Tracking all of India: "India" in your locations keeps every job in the country, and your cities rank first."""

from app.models import JobPosting, User, utcnow
from app.services import fetching
from app.services.filters import location_ok, outside_cities, wants_all_india
from app.services.matching import OUTSIDE_CITIES_PENALTY, display_score, pref_text
from app.user_settings import Preferences

from .conftest import register

NCR_ONLY = Preferences(locations=["Noida", "Gurugram", "Delhi"])
ALL_INDIA = Preferences(locations=["Noida", "Gurugram", "Delhi", "India"])


def _job(location, keyword_score=70.0, user_id=1, **kw):
    return JobPosting(user_id=user_id, source="greenhouse:acme", title="Software Engineer", company="Acme",
                      location=location, keyword_score=keyword_score, dedupe_key=f"k|{location}", url=f"https://x.example/{location}",
                      fetched_at=utcnow(), seen_at=utcnow(), status="new", **kw)


def test_only_listing_india_makes_the_search_all_of_india():
    assert not wants_all_india(NCR_ONLY)
    assert wants_all_india(ALL_INDIA)
    assert not location_ok("Bengaluru, Karnataka, India", NCR_ONLY)  # your cities only: Bengaluru is dropped
    assert location_ok("Bengaluru, Karnataka, India", ALL_INDIA)  # all of India: it is kept


def test_a_job_outside_your_cities_is_marked_only_when_you_track_all_of_india():
    assert outside_cities("Bengaluru, Karnataka, India", ALL_INDIA)
    assert outside_cities("Pune", ALL_INDIA)
    assert not outside_cities("Gurugram, Haryana, India", ALL_INDIA)  # your city
    assert not outside_cities("Noida; Bengaluru", ALL_INDIA)  # one of its places is yours
    assert not outside_cities("Bangalore", NCR_ONLY)  # not tracking all of India: nothing is "outside"
    assert not outside_cities("Bengaluru", Preferences(locations=["India"]))  # no cities to be outside of


def test_a_job_with_no_city_or_a_remote_job_is_not_marked_outside():
    for where in (None, "", "India", "Remote", "Remote - India"):
        assert not outside_cities(where, ALL_INDIA), where


def test_the_score_shown_is_lower_outside_your_cities_for_ai_and_keyword_scores():
    here, there = _job("Noida"), _job("Bengaluru")
    assert display_score(here, "fresher", ALL_INDIA) == 70.0
    assert display_score(there, "fresher", ALL_INDIA) == 70.0 - OUTSIDE_CITIES_PENALTY
    assert display_score(there, "fresher", NCR_ONLY) == 70.0  # unchanged when you track only your cities
    assert display_score(there, "fresher") == 70.0  # and with no preferences
    reviewed = _job("Bengaluru", ai_score=82)
    assert display_score(reviewed, "fresher", ALL_INDIA) == 82.0 - OUTSIDE_CITIES_PENALTY
    assert display_score(_job("Pune", keyword_score=4.0), "fresher", ALL_INDIA) == 0.0  # never below 0


def test_the_ai_is_told_the_cities_are_preferred_and_not_to_mark_the_city_down_itself():
    text = pref_text(ALL_INDIA)
    assert "anywhere in India" in text and "Noida, Gurugram, Delhi" in text and "Don't lower a score" in text
    assert "anywhere in India" not in pref_text(NCR_ONLY)


def test_searches_by_place_go_country_wide_when_you_track_all_of_india():
    assert fetching.search_terms(NCR_ONLY).places == ["Noida", "Gurugram", "Delhi"]
    assert fetching.search_terms(ALL_INDIA).places == []  # [] means all of India to every search source
    assert fetching.search_terms(ALL_INDIA).india


def test_discover_lists_jobs_outside_your_cities_lower_and_marked(client, session_factory):
    h = register(client)
    client.put("/api/settings/preferences", json={"roles": ["software engineer"], "locations": ["Noida", "India"],
                                                  "min_score": 0}, headers=h)
    with session_factory() as db:
        uid = db.query(User).one().id
        db.add_all([_job("Noida, Uttar Pradesh, India", user_id=uid), _job("Bengaluru, Karnataka, India", user_id=uid)])
        db.commit()
    rows = client.get("/api/jobs", params={"status": "new"}, headers=h).json()
    assert [(r["location"], r["score"], r["outside_cities"]) for r in rows] == [
        ("Noida, Uttar Pradesh, India", 70.0, False), ("Bengaluru, Karnataka, India", 60.0, True)]
    # a minimum score above the lower one keeps only your city, so the lower job is reachable by lowering the filter
    strict = client.get("/api/jobs", params={"status": "new", "min_score": 65}, headers=h).json()
    assert [r["location"] for r in strict] == ["Noida, Uttar Pradesh, India"]


def test_an_office_in_an_indian_city_that_allows_remote_is_kept_when_you_track_all_of_india():
    all_india = ALL_INDIA.model_copy(update={"remote_ok": False})
    ncr_only = NCR_ONLY.model_copy(update={"remote_ok": False})
    for where in ("Bengaluru, India, Remote", "Bengaluru, Remote", "Hyderabad (Remote)", "Mumbai, MH, Remote"):
        assert location_ok(where, all_india), where  # a job in India, with remote as an option
        assert not location_ok(where, ncr_only), where  # not in your cities
    for where in ("India (Remote)", "Remote - India", "India, Remote"):
        assert not location_ok(where, all_india), where  # no office: a remote job, which you've turned off
        assert location_ok(where, Preferences(locations=["India"], remote_ok=True)), where
    assert location_ok("Gurugram, Remote", ncr_only)  # your city, as before


def test_engineer_titles_written_in_short_form_are_not_dropped_as_other_departments():
    from app.services.filters import filter_reason
    from app.services.sources.base import RawPosting

    for title in ("SDET", "Systems Engr I", "Application Engr II", "QNX / Linux Expert"):
        p = RawPosting(source="workday:x", external_id="1", url="https://x.example/1", title=title, company="Acme",
                       location="Noida, India", description="")
        assert filter_reason(p, Preferences(locations=["Noida"], level="junior"), company=True) in (None, "level"), title
