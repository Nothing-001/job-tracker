"""The years of experience a job asks for: read from its description, and too many of them keep it off your lists. The
wordings are from real descriptions; a number that asks for nothing must not hide a job you could get."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import JobPosting, User, utcnow
from app.services import fit

from .conftest import register
from .test_discovery import _prefs


@pytest.mark.parametrize(("text", "years"), [
    ("Requirements: 5+ years of software engineering experience. 2+ years of ML experience.", 5),
    ("Minimum 4 years' experience in backend development", 4),
    ("Experience of min. 3 years with Java", 3),
    ("2+ years of relevant work experience and a Bachelors degree, OR 5+ years of relevant work experience", 2),
    ("6–9 years of relevant experience in ML Engineering", 6),
    # without the word experience
    ("You have 5+ years as a Data Scientist or ML Engineer.", 5),
    ("3+ years of programming in a modern language", 3),
    ("B.E/B.Tech/M.Tech\n4 to 8 Years", 4),
    ("Minimum of 12 years working as a system administrator", 12),
    # in words
    ("Four or more years of hands-on experience", 4),
    ("At least five years of experience", 5),
    ("two (2) years of applicable experience", 2),
    # other dashes, decimals, and lists that lost their line breaks
    ("Typically 5 ~ 8 years experience", 5),
    ("0.5 - 5 years of software development experience", 0),
    ("1.5+ years of development experience", 1),
    ("in a related field.2- 4 years of experience building web applications", 2),
    ("or a related field0- 3 years of relevant experience", 0),
    # open to someone with none
    ("with up to 3 years of professional experience", 0),
    ("Early career (less than 2 years experience)", 0),
    ("Experience: Fresher - 3 years", 0),
    # a degree's length comes first, then the years asked for
    ("4 year degree or equivalent experience\n1+ years of software development experience", 1),
    ("Desired Skills & Experience\n4 year Bachelor's or Master's degree\n1-3 years of experience in analytics", 1),
    # a section of its own after the wishes, and headings that only sound like wishes
    ("Good to have\n• AWS\n• GCP\n• Azure\nJob details\n• Experience: 5–9 years\n• Education: B.Tech", 5),
    ("Good to have skills : NA\nMinimum 3 Year(s) Of Experience Is Required\nQualification : 15 years full time education", 3),
    ("You should also have:\n3- 5 years of relevant experience", 3),
])
def test_the_years_a_job_asks_for(text, years):
    assert fit.stated_years(text) == years


@pytest.mark.parametrize("text", [
    None,
    "",
    "Adobe has been changing the world for over 40 years.",
    "We have been in business for 12 years and love Python.",
    "Creating great customer experiences for nearly 10 years.",
    "Over the past three years we've launched two products. Experience it yourself.",
    "Articulate a 2–3 year vision for the team.",
    "We are two to three years ahead of everyone else.",
    "A 4-year degree in Computer Science.",
    # a degree is enough
    "A degree in Electronics (or 5 years of relevant experience)",
    "Bachelor's degree OR 3+ years of equivalent work experience",
    # wishes
    "Preferred Experience: 5+ years in network engineering",
    "The Preferred – You Might Also Have:\n\nMinimum of 3 years' experience as an administrator",
    "What would be great to have\n\nA degree in finance\n\nIndustry certifications\n\n3-5 years of experience in payments",
    "3 to 4 years analytics/Internship experience is a plus.",
])
def test_numbers_that_ask_for_nothing(text):
    assert fit.stated_years(text) is None


def test_three_years_are_too_many_for_an_early_search():
    assert fit.over_level(3, "fresher") and fit.over_level(3, "junior") and not fit.over_level(2, "fresher")
    assert not fit.over_level(8, "any") and not fit.over_level(None, "fresher") and not fit.over_level(0, "fresher")


# ------------------------------------------------------------------ on Discover
@pytest.fixture
def shown(client, db):
    """What a tab lists, and how many jobs it leaves out for the years they ask for."""
    h = register(client)
    _prefs(client, h, locations=["India"], level="fresher", min_score=0)
    uid = db.scalar(select(User.id))
    old = utcnow() - timedelta(days=12)  # no check has confirmed it since
    for title, source, text, more in [
        ("Software Engineer", "greenhouse:acme", "Python. 0-2 years of experience.", {}),
        ("Backend Engineer", "greenhouse:acme", "Go. 5+ years of experience.", {}),
        ("Data Engineer", "alert:linkedin", "Spark. 3-6 years of experience.", {}),
        ("Platform Engineer", "manual", "You imported it. 8+ years of experience.", {}),
        ("ML Engineer", "greenhouse:acme", "You saved it. 4+ years of experience.", {"status": "saved"}),
        ("Cloud Engineer", "greenhouse:acme", "AWS. 7+ years of experience.", {"fetched_at": old}),
    ]:
        db.add(JobPosting(user_id=uid, source=source, dedupe_key=title, title=title, company="Acme", location="Noida, India",
                          description=text, keyword_score=50, **more))
    db.commit()

    def ask(**params):
        page = client.get("/api/jobs", params=params, headers=h).json()
        return {p["title"] for p in page["items"]}, page["hidden"]
    ask.h = h
    return ask


def test_a_job_asking_for_too_much_is_hidden_and_counted(client, shown):
    assert shown() == ({"Software Engineer", "Platform Engineer"}, 2)
    assert client.get("/api/overview/sidebar", headers=shown.h).json()["jobs"] == 2  # the badge counts what the list shows
    assert shown(q="backend") == (set(), 1) and shown(origin="alerts") == (set(), 1)
    assert shown(status="unverified") == (set(), 1)
    assert shown(status="saved") == ({"ML Engineer"}, 0)


@pytest.mark.parametrize("change", [{"hide_over_level": False}, {"level": "any"}])
def test_showing_them_again_works_at_once(client, shown, change):
    assert client.put("/api/settings/preferences", json=change, headers=shown.h).status_code == 200
    assert shown() == ({"Software Engineer", "Platform Engineer", "Backend Engineer", "Data Engineer"}, 0)
    assert shown(status="unverified") == ({"Cloud Engineer"}, 0)
