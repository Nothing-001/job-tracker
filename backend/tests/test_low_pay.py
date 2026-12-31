"""A job that's certain to pay less than you'd accept scores low. Certain means that its posting states the pay, or that you typed
it: Kush asked for it on 26 Dec 2026 and doesn't trust an estimate to decide this."""

import pytest
from sqlalchemy import select

from app.models import JobPosting, User, utcnow
from app.services.listing import pays_less
from app.services.matching import ai_rerank, ai_verdict, display_score, not_for_you
from app.services.pay import make_pay, parse_pay, surely_at_most, typed_pay
from app.user_settings import Preferences, preferences_of

from .conftest import JobsAI, register
from .test_discovery import _prefs


def _pays(lo, hi, period="year", source="posting", currency="INR"):
    return make_pay(lo, hi, currency, period, source, "medium" if source == "ai" else "high", upto=lo is None).as_dict()


def _job(pay, title="AI/ML Fresher", **kw):
    return JobPosting(source="serpapi", title=title, company="Acme", location="Noida, India", pay=pay, keyword_score=80.0,
                      **{"ai_score": 63, "ai_gaps": ["No NLP project"], **kw})


@pytest.mark.parametrize(("pay", "why"), [
    (_pays(25_000, 30_000, "month"), "Pays at most 3.6 lakhs a year; you want 6 or more"),
    (_pays(400_000, 400_000), "Pays at most 4 lakhs a year; you want 6 or more"),
    (_pays(None, 500_000), "Pays at most 5 lakhs a year; you want 6 or more"),
    (typed_pay("4.5").as_dict(), "Pays at most 4.5 lakhs a year; you want 6 or more"),
])
def test_a_job_certain_to_pay_too_little_scores_low_and_says_why(pay, why):
    job, prefs = _job(pay), Preferences(least_pay=6)
    assert not_for_you(job, prefs) == why and display_score(job, prefs) == 10
    assert ai_verdict(job, prefs) == (10, [why, "No NLP project"])
    job.ai_gaps = ["The listed pay is low", "No NLP project"]
    assert ai_verdict(job, prefs) == (10, job.ai_gaps)  # said once
    assert display_score(job, Preferences(least_pay=0)) == 63  # any pay will do
    # Another reason is named first and scores 35. The pay still counts for more.
    job.description, prefs.level = "Asks for 6+ years of experience.", "fresher"
    assert not_for_you(job, prefs) == "Asks for 6+ years of experience" and display_score(job, prefs) == 10
    assert display_score(job, prefs.model_copy(update={"least_pay": 0})) == 35


@pytest.mark.parametrize("pay", [
    None,
    _pays(300_000, 450_000, source="ai"),  # an estimate decides nothing, however low
    parse_pay("Estimated starting salary: 3-4 LPA").as_dict(),
    _pays(300_000, 800_000),  # it may well pay enough
    _pays(600_000, 600_000),
    _pays(18, 20, "hour", currency="USD"),
])
def test_a_pay_that_is_uncertain_or_enough_changes_nothing(pay):
    assert not_for_you(_job(pay), Preferences(least_pay=6)) is None and display_score(_job(pay), Preferences(least_pay=6)) == 63


@pytest.mark.parametrize("internship", [
    {"title": "Software Engineer Intern"}, {"title": "ML Trainee", "description": "Key technical areas for this internship include Python."},
])
def test_a_stipend_isnt_a_years_pay(internship):
    job = _job(_pays(20_000, 25_000, "month"), **internship)
    assert not_for_you(job, Preferences(least_pay=6)) is None and not pays_less(job, 6)


def test_no_ai_is_spent_on_one(client, db):
    h = register(client)
    _prefs(client, h, career_sites=[], use_adzuna=False, locations=["Noida"], level="fresher", least_pay=6)
    client.post("/api/resumes", json={"name": "base", "content": "Python SQL backend"}, headers=h)
    me = db.scalar(select(User))
    low, unsure = (_job(_pays(300_000, 350_000, source=source), title=f"Engineer, {source}", user_id=me.id, dedupe_key=source, ai_score=None,
                        description="Python.", fetched_at=utcnow()) for source in ("posting", "ai"))
    db.add_all([low, unsure])
    db.commit()
    assert ai_rerank(db, me, JobsAI(), preferences_of(db, me), 12) == 1 and (low.ai_score, unsure.ai_score) == (None, 70)
    shown = {j["title"]: (j["score"], j["not_for_you"]) for j in client.get("/api/jobs?status=new", headers=h).json()["items"]}
    assert shown == {"Engineer, posting": (10, "Pays at most 3.5 lakhs a year; you want 6 or more"), "Engineer, ai": (70, None)}


@pytest.mark.parametrize("text", [
    "Estimated annual compensation of \u20b94\u20136 LPA based on AmbitionBox/Levels.fyi benchmarks",
    "CTC 5 LPA, as reported on Glassdoor",
])
def test_what_another_site_reckons_isnt_stated_pay(text):
    assert parse_pay(text) is None
    stated = parse_pay(f"{text}\nThe CTC for this role is 7 LPA.")
    assert stated and stated.max == 700_000 and stated.confidence == "high"  # the employer's own figure still counts


def test_a_pay_the_posting_calls_an_estimate_is_shown_but_isnt_certain():
    """An employer writes it as well as a blog: "The estimated salary range for this role is \u20b91,670,600 - \u20b94,176,500"."""
    pay = parse_pay("COMPENSATION - The estimated salary range for this role is \u20b91,670,600 - \u20b94,176,500.")
    assert pay and (pay.min, pay.max, pay.source, pay.confidence) == (1_670_600, 4_176_500, "posting", "medium")
    assert surely_at_most(pay.as_dict()) is None
