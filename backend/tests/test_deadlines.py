"""The last day a job takes applications, read from its text. Campus drives name one, and boards leave them up for weeks after: one
that had closed on 9 December stood sixth on Kush's list on the 26th, with a score of 80."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models import Application, JobPosting, User, utcnow
from app.services.fit import apply_by
from app.services.matching import ai_rerank, ai_verdict, display_score
from app.user_settings import Preferences, preferences_of

from .conftest import JobsAI, register
from .test_discovery import _prefs

POSTED = date(2026, 12, 2)


@pytest.mark.parametrize(("text", "day"), [
    # from real postings
    ("Apply before December 9, 2026. Cognizant has officially opened its drive", date(2026, 12, 9)),
    ("ranging from 4 LPA to 6.75 LPA before the registration deadline on 09 December 2026 (11:59 PM IST).", date(2026, 12, 9)),
    ("are eligible to apply via Superset before 26 December 2026. Below", date(2026, 12, 26)),
    ("Application closing date: 9 Dec 2026", date(2026, 12, 9)),
    ("The application window is expected to close on: 12/08/2026", date(2026, 12, 8)),  # 12 August had gone when it was posted
    ("The application window is expected to close on: 04/29/2027", date(2027, 4, 29)),
    ("Apply By 1 Jan' 27\n\nPosted 3 weeks ago", date(2027, 1, 1)),
    ("Deadline: 2027-01-16 23:59:59", date(2027, 1, 16)),
    # other ways to say it
    ("Last date to apply: 15th January", date(2027, 1, 15)),  # the one closest to when it was posted
    ("Last date to apply is 28 November", date(2026, 11, 28)),
    ("Applications will be accepted until January 5, 2027", date(2027, 1, 5)),
    ("Applications close 2027-01-31", date(2027, 1, 31)),
    ("Register by 20 Dec. for round one\nRegister by 10 January for round two", date(2027, 1, 10)),
    ("Apply by 01/02/2027", date(2027, 2, 1)),  # 2 January or 1 February: the later
])
def test_the_last_day_to_apply(text, day):
    assert apply_by(text, POSTED) == day


@pytest.mark.parametrize("text", [
    "",
    "Apply now! Posted 10 Dec 2026",
    "Contract end date: 31 December 2026",
    "Start date: 1 July 2027",
    "The 2027 batch may apply; joining by 15 July 2027",
    "Our offices close on 25 December.",
    "Must be graduating by May 2027",
    "You will apply machine learning until it works, 24 hours a day",
    "Apply by 31 February 2027",
    "Applications closed on 9 December 2019",  # a page's old text
])
def test_days_that_are_no_deadline(text):
    assert apply_by(text, POSTED) is None


def _job(days, source="jsearch", seen=0, **kw):
    """A job found a week ago whose applications close `days` from today, last seen `seen` days ago."""
    day = date.today() + timedelta(days=days)
    return JobPosting(**{"source": source, "title": "GenC (Software Engineer)", "company": "Cognizant", "location": "Noida, India", "keyword_score": 80.0,
                         "ai_score": 90, "ai_gaps": ["No active backlogs?"], "posted_at": utcnow() - timedelta(days=7), "fetched_at": utcnow() - timedelta(days=7),
                         "seen_at": utcnow() - timedelta(days=seen), "description": f"For the 2027 batch. Apply before {day:%B} {day.day}, {day.year}.", **kw})


def _said(days):
    day = date.today() + timedelta(days=days)
    return f"{day.day} {day:%b}" + (f" {day.year}" if day.year != date.today().year else "")


def test_a_job_whose_deadline_has_passed_scores_low_and_says_so():
    job, why = _job(-1), f"Applications closed on {_said(-1)}"
    assert display_score(job, Preferences()) == 35 and ai_verdict(job, Preferences()) == (35, [why, "No active backlogs?"])
    job.ai_gaps = ["The deadline has passed"]
    assert ai_verdict(job, Preferences())[1] == job.ai_gaps  # said once
    assert display_score(_job(0), Preferences()) == display_score(_job(5), Preferences()) == 90  # the last day still counts


def test_a_company_that_still_lists_it_has_given_more_time():
    assert display_score(_job(-3, source="lever:acme", seen=0), Preferences()) == 90
    assert display_score(_job(-3, source="lever:acme", seen=5), Preferences()) == 35  # not since the day passed
    assert display_score(_job(-3, source="serpapi", seen=0), Preferences()) == 35  # a board leaves old ones up


@pytest.fixture
def mine(client, db):
    h = register(client)
    _prefs(client, h, career_sites=[], use_adzuna=False, locations=["Noida"], level="fresher")
    client.post("/api/resumes", json={"name": "base", "content": "Python SQL backend"}, headers=h)
    me = db.scalar(select(User))

    def add(days, **kw):
        job = _job(days, user_id=me.id, dedupe_key=str(days), title=f"Engineer, Team {days}", **kw)
        db.add(job)
        db.commit()
        return job
    return h, me, add


def test_the_list_shows_the_day_and_no_ai_is_spent_on_one_that_is_over(client, db, mine):
    h, me, add = mine
    over, ahead, plain = add(-1, ai_score=None), add(5, ai_score=None), add(99, ai_score=None, description="Python.")
    assert ai_rerank(db, me, JobsAI(), preferences_of(db, me), 12) == 2 and over.ai_score is None
    shown = {j["id"]: (j["deadline"], j["not_for_you"]) for j in client.get("/api/jobs?status=new", headers=h).json()["items"]}
    assert shown == {over.id: (f"applications closed {_said(-1)}", f"Applications closed on {_said(-1)}"),
                     ahead.id: (f"apply by {_said(5)}", None), plain.id: (None, None)}


def test_the_day_goes_along_to_the_pipeline(client, db, mine):
    """There it's in Upcoming, the calendar and the morning summary."""
    h, _me, add = mine
    for days, kept in ((5, date.today() + timedelta(days=5)), (-1, None)):
        client.post(f"/api/jobs/{add(days).id}/add", headers=h)
        db.expire_all()
        assert db.scalars(select(Application).order_by(Application.id.desc())).first().deadline == kept


def test_a_job_without_dates_of_its_own_is_read_too():
    assert display_score(JobPosting(source="manual", title="Engineer", ai_score=70, description="Apply before 1 January 2020."), Preferences()) == 70
