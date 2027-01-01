"""What companies paid at your campus, from a list you have: the best thing to go by where a posting says nothing, but only at the
same company, for a job for somebody who starts out, and never as something certain."""

from datetime import datetime

import httpx
import pytest

from app.models import utcnow
from app.services import campus, files
from app.services import pay_estimates as PE
from app.services.matching import pays_too_little
from app.services.pay import Pay, surely_at_most
from app.services.postings import keep_stated_pay
from app.services.sources.plans import Plan
from app.user_settings import get_user_settings, preferences_of

from .conftest import JobsAI
from .test_discovery import _mock, _prefs, _refresh
from .test_pay_estimates import L, _raw, _stated, job, me  # noqa: F401 - fixtures

HEAD = "company,also,years,offers,low,middle,high\n"
TOLD = "What it paid graduates it hired at the candidate's college: "
ACME = "Acme,Acme Labs|Acme Semiconductor India,2022-23,44,19,24,31.5\n"


@pytest.fixture
def paid(me):  # noqa: F811 - the fixture above
    """Write your list: paid("Acme,,2023,5,10,12,14")."""
    path = files.campus_pay(me[1].id)
    path.parent.mkdir(parents=True, exist_ok=True)
    yield lambda text, encoding="utf-8": path.write_text(HEAD + text, encoding=encoding)
    path.unlink(missing_ok=True)


def _tell(db, me, *jobs):  # noqa: F811
    ai = JobsAI()
    assert PE.estimate(db, me[1], ai, list(jobs)) == len(jobs)
    return ai.calls[0]


def test_a_job_is_priced_next_to_what_its_company_paid_on_campus(db, me, job, paid):  # noqa: F811
    paid(ACME)
    here, elsewhere = job("Software Engineer", "Acme Labs Pvt Ltd"), job("Software Engineer", "Zeta")
    asked = _tell(db, me, here, elsewhere)
    assert asked.count(TOLD) == 1 and TOLD + "19 to 31.5 LPA for the middle half of 44 offers in 2022-23, 24 in the middle. An engineer" in asked
    assert here.pay == Pay(8 * L, 12 * L, "INR", "year", "ai", "medium", by="anthropic_api",
                           note="AI estimate: fresher, next to what Acme paid on campus in 2022-23 (19 to 31.5 LPA)")
    assert (elsewhere.pay.confidence, "campus" in elsewhere.pay.note) == ("low", False)


def test_the_companys_own_postings_count_beside_it(db, me, job, paid):  # noqa: F811
    paid("Acme,,2021,3,12,12,12\n")
    job("Data Engineer", pay=_stated(10 * L, 14 * L))
    target = job("Software Engineer")
    assert "- Data Engineer at Acme: 10 to 14 LPA" in _tell(db, me, target)
    assert target.pay.note == "AI estimate: fresher, next to what Acme paid on campus in 2021 (12 LPA) and its known pay: Data Engineer, 10 to 14 LPA"


@pytest.mark.parametrize("other", [
    {"title": "Software Engineering Intern"},  # a stipend isn't a salary
    {"title": "Senior Software Engineer"},
    {"title": "Software Engineer", "description": "Python. 5+ years of experience."},
])
def test_it_says_nothing_about_internships_or_people_with_experience(db, me, job, paid, other):  # noqa: F811
    paid(ACME)
    target = job(**other)
    assert TOLD not in _tell(db, me, target) and "campus" not in target.pay.note


def test_it_is_no_figure_of_other_companies_jobs_and_never_certain(db, me, job, paid):  # noqa: F811
    paid("Acme,,2023,44,3,3,3\n")
    target = job("Software Engineer")
    assert PE.RealFigures(db, me[1]).all == []  # what a campus pays would draw everybody else's estimate to it
    _tell(db, me, target)
    wants_more = preferences_of(db, me[1]).model_copy(update={"least_pay": 20})
    assert surely_at_most(target.pay) is None and pays_too_little(target, wants_more) is None


def test_what_a_company_pays_is_believable_at_that_company(db, me, job, paid):  # noqa: F811
    """Palo Alto Networks pays three times what most do: beside the others' pay alone, its own would be dropped as a slip."""
    class Says(JobsAI):
        def pay(self, job):
            return {"level": "fresher", "lpa_low": 45, "lpa_high": 60}

    for i in range(PE.ENOUGH):
        job("Software Engineer", f"Company {i}", pay=_stated((6 + i) * L, (10 + i) * L))
    here, elsewhere = job("Software Engineer"), job("Software Engineer", "Zeta")
    paid("Acme,,2023,6,50,55,58\n")
    assert PE.estimate(db, me[1], Says(), [here, elsewhere]) == 1 and here.pay and not elsewhere.pay


def test_an_estimate_made_before_is_made_again_once(db, me, job, paid):  # noqa: F811
    keep_stated_pay(db, me[1], [_raw("Data Engineer", company="Beta")], [])  # an estimate beside this one is "medium" already
    jobs = [job("Software Engineer", company, keyword_score=90.0) for company in ("Acme", "Beta", "Zeta")]
    ai, prefs = JobsAI(), preferences_of(db, me[1])

    def check() -> list[int]:
        before = len(ai.asked)
        PE.estimate_waiting(db, me[1], ai, prefs, lambda *step: None)
        return sorted(i for _, ids in ai.asked[before:] for i in ids)

    acme, beta, _ = ids = [p.id for p in jobs]
    assert (check(), check()) == (ids, [])
    paid(ACME + "Beta,,2022,9,11,12,13\n")
    assert (check(), check()) == ([acme, beta], [])
    paid(ACME + "Beta,,2027,9,14,15,16\n")  # next year's list
    assert (check(), check()) == ([beta], [])


def test_the_list_is_read_as_a_spreadsheet_saves_it(db, me, paid):  # noqa: F811
    assert campus.paid(me[1].id) == {}  # there is none
    paid("\n" + ACME + "Beta Pvt Ltd,,2020,3,,8,\n Gamma , ,2023,4, 9 , 10.25 , 11 \n,,2023,3,1,2,3\n", encoding="utf-8-sig")  # no line for a figure that's missing, or a name
    found = campus.paid(me[1].id)
    assert set(found) == {"acme", "acme labs", "acme semiconductor", "gamma"}
    assert found["acme"] is found["acme labs"] and str(found["gamma"]) == "9 to 11 LPA for the middle half of 4 offers in 2023, 10.2 in the middle"


def test_a_check_asks_google_for_the_best_payers_it_cant_read(client, db, me, paid, monkeypatch, settings):  # noqa: F811
    """PhonePe's board was looked for by an earlier check and not found: with your list, it's the first one Google is asked for."""
    h, user = me
    settings(jsearch_api_key="k")
    paid("PhonePe,,2023,16,30,30.5,34\n")
    _prefs(client, h, companies=["phonepe"], career_sites=[], use_adzuna=False, use_jsearch=True, use_himalayas=False, least_pay=12)
    get_user_settings(db, user).discovery_report = {"sources": [{"token": "auto:phonepe", "skipped": "no_feed"}],
                                                    "resolved": {"auto:phonepe": {"to": None, "at": utcnow().isoformat()}}}
    db.commit()
    monkeypatch.setattr(Plan, "searches", lambda self: iter((1, 2)))  # every second one is a company's
    monkeypatch.setattr("app.services.fetching.utcnow", lambda: datetime(2027, 1, 1))  # a month whose turn begins with somebody else
    asked = []

    def google(request):
        asked.append(request.url.params.get("query"))
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": []}})

    _mock(monkeypatch, google)
    _refresh(client, h)
    assert [q for q in asked if q][1].endswith("at PhonePe in India")
