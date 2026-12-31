"""Discover's list reaches every job. It used to send the 200 best matches and leave the rest to the badge's count, so
"Newest first" and "Highest pay first" only sorted those 200."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import JobPosting, User, utcnow
from app.services import notify
from app.services.pay import yearly_inr

from .conftest import register
from .test_discovery import _prefs

JOBS = 230
SOURCES = ("greenhouse:acme", "alert:linkedin", "adzuna")  # one of each origin, in turn


@pytest.fixture
def me(client, db):
    """230 jobs on New. The lower a job's match, the newer it is and the better it pays."""
    h = register(client)
    _prefs(client, h, locations=["India"], level="fresher", min_score=50)
    uid = db.scalar(select(User.id))
    for i in range(JOBS):
        db.add(JobPosting(
            user_id=uid, source=SOURCES[i % 3], dedupe_key=f"k{i}", title="Software Engineer", company=f"Acme {i}",
            location="Bengaluru, India", description="Python", keyword_score=90 - i * 0.3, fetched_at=utcnow(),
            posted_at=utcnow() - timedelta(hours=JOBS - i),
            pay={"min": None, "max": 1_000_000 + i, "currency": "INR", "period": "year", "source": "posting", "confidence": "high",
                 "note": ""},
        ))
    db.commit()
    return h


def _page(client, h, **params):
    r = client.get("/api/jobs", params=params, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_every_job_is_on_some_page(client, me):
    seen: list[int] = []
    while True:
        page = _page(client, me, offset=len(seen))
        if not page["items"]:
            break
        assert page["total"] == JOBS and len(page["items"]) <= 50
        seen += [p["id"] for p in page["items"]]
    assert len(seen) == len(set(seen)) == JOBS


@pytest.mark.parametrize(("sort", "first"), [("match", "Acme 0"), ("newest", f"Acme {JOBS - 1}"), ("pay", f"Acme {JOBS - 1}")])
def test_sorting_covers_every_job_not_one_page(client, me, sort, first):
    assert _page(client, me, sort=sort, limit=1)["items"][0]["company"] == first


def test_jobs_below_your_minimum_are_counted_and_listed_apart(client, me, db):
    """With AI on, a job it hasn't reviewed waits in its own group. One it scored low, or that asks for more experience
    than your level, doesn't."""
    _prefs(client, me, locations=["India"], level="fresher", min_score=50, hide_over_level=False)
    low = db.scalars(select(JobPosting).where(JobPosting.keyword_score < 50).order_by(JobPosting.id)).all()
    low[0].ai_score, low[1].description = 20, "Python. 6+ years of experience."
    db.commit()
    page = _page(client, me, min_score=50, limit=500)
    assert page["total"] == JOBS - len(low) and all(p["score"] >= 50 for p in page["items"])
    assert (page["waiting"], page["reviewed_below"]) == (len(low) - 2, 2)
    waiting = _page(client, me, min_score=50, group="waiting", limit=500)
    assert waiting["total"] == len(waiting["items"]) == len(low) - 2
    assert {low[0].id, low[1].id}.isdisjoint(p["id"] for p in waiting["items"])
    assert _page(client, me, min_score=50, group="below")["total"] == len(low)
    # The badge beside the menu, the board and the list the website opens with all count the same jobs.
    assert _page(client, me, min_score="yours")["total"] == page["total"]
    for name, number in {"sidebar": "jobs", "board": "matches"}.items():
        assert client.get(f"/api/overview/{name}", headers=me).json()[number] == page["total"]


def test_a_minimum_pay_leaves_out_what_pays_less_and_says_how_many(client, me, db):
    """By the top of a job's range. A job whose pay isn't known stays, and so does an internship: a stipend isn't a year's pay."""
    def pay(lo, hi, source="posting", **kw):
        return {"min": lo, "max": hi, "currency": "INR", "period": "year", "source": source, "confidence": "high", "note": "", **kw}

    unknown, foreign, estimated, called_so, stated, elsewhere, wide, intern, low = db.scalars(
        select(JobPosting).order_by(JobPosting.id).limit(9)).all()
    unknown.pay, foreign.pay = None, pay(5, 9, currency="XYZ")
    estimated.pay, called_so.pay = pay(400_000, 800_000, "ai", confidence="low"), pay(400_000, 800_000, confidence="medium")
    stated.pay, wide.pay = pay(700_000, 800_000), pay(500_000, 900_000)
    elsewhere.pay = pay(550_000, 650_000, "listing", confidence="medium")  # another site states it: not certain, but no estimate
    intern.title, intern.pay = "Software Engineer Intern", pay(20_000, 25_000, period="month")
    low.pay, low.keyword_score = pay(300_000, 300_000, "ai", confidence="low"), 10
    db.commit()
    page, everything = _page(client, me, min_score=50, min_pay=9, limit=500), _page(client, me, min_score=50, limit=500)
    gone = {p["id"] for p in everything["items"]} - {p["id"] for p in page["items"]}
    assert gone == {estimated.id, called_so.id, stated.id, elsewhere.id} and page["total"] == everything["total"] - 4
    assert (page["pays_less"], page["by_estimate"]) == (4, 2) and (everything["pays_less"], everything["by_estimate"]) == (0, 0)
    assert page["waiting"] == everything["waiting"] - 1  # the one below your minimum score
    assert page["counts"] == everything["counts"] and page["hidden"] == everything["hidden"]


def test_where_the_pay_slider_starts_is_yours_and_what_it_leaves_out_is_counted_nowhere(client, me, db):
    """Settings has two lowest pays. This one lowers no score: an estimate counts, too, and moving the slider brings the jobs back."""
    jobs = db.scalars(select(JobPosting).where(JobPosting.keyword_score >= 50).order_by(JobPosting.id).limit(3)).all()
    for job, (most, source) in zip(jobs, [(9, "ai"), (8, "ai"), (4, "posting")], strict=True):
        job.pay = {"min": 100_000 * most, "max": 100_000 * most, "currency": "INR", "period": "year", "source": source,
                   "confidence": "high" if source == "posting" else "low", "note": ""}
    db.commit()

    def opens_with():
        page = _page(client, me, min_score="yours", min_pay="yours", limit=500)
        numbers = [client.get(f"/api/overview/{name}", headers=me).json()[number] for name, number in {"sidebar": "jobs", "board": "matches"}.items()]
        named = notify.strong_new_matches(db, db.scalar(select(User)), [j.id for j in jobs])
        assert numbers == [page["total"]] * 2 == [len(page["items"])] * 2 and [p.id for p, _ in named] == [p["id"] for p in page["items"] if p["id"] in {j.id for j in jobs}]
        return page["total"], page["pays_less"], client.get("/api/overview/discover", headers=me).json()["min_pay"]

    _prefs(client, me, locations=["India"], level="fresher", min_score=50, least_pay=0)
    every, *rest = opens_with()
    assert rest == [0, 0]  # any pay, until you say so
    _prefs(client, me, locations=["India"], level="fresher", min_score=50, least_pay=0, min_pay=9)
    assert opens_with() == (every - 2, 2, 9)
    assert _page(client, me, min_score="yours", min_pay=0)["total"] == every  # the slider, moved to Any
    assert {p["score"] for p in _page(client, me, limit=500)["items"] if p["id"] in {j.id for j in jobs}} == {j.keyword_score for j in jobs}
    _prefs(client, me, locations=["India"], level="fresher", min_score=50, least_pay=6, min_pay=9)
    assert opens_with() == (every - 2, 1, 9)  # the one that states less than you'd accept is below your minimum score by now
    jobs[0].gone = 1  # its own site says so, once: it stays on the list until that's sure, but nobody is told about it
    db.commit()
    assert [p.id for p, _ in notify.strong_new_matches(db, db.scalar(select(User)), [j.id for j in jobs])] == []
    assert _page(client, me, min_score="yours", min_pay="yours")["total"] == every - 2


def test_the_pay_slider_starts_where_the_slider_can_stand(client, me):
    for pay in (31, -1, 7.5):
        assert client.put("/api/settings/preferences", json={"min_pay": pay}, headers=me).status_code == 422
        assert client.get("/api/jobs", params={"min_pay": pay}, headers=me).status_code == (422 if pay < 0 else 200)


def test_where_from_filters_the_list_and_leaves_the_counts(client, me):
    counts = _page(client, me)["counts"]
    assert counts == {"all": JOBS, "company": 77, "alerts": 77, "boards": 76}
    alerts = _page(client, me, origin="alerts", limit=500)
    assert alerts["total"] == 77 and {p["origin"] for p in alerts["items"]} == {"alerts"}
    assert alerts["counts"] == counts  # what the other choices would show


def test_a_search_narrows_all_of_it(client, me):
    page = _page(client, me, q=" acme 229 ")
    assert [p["company"] for p in page["items"]] == ["Acme 229"] and page["counts"]["all"] == 1
    assert _page(client, me, q="   ")["total"] == JOBS  # only spaces: no search


@pytest.mark.parametrize("bad", [{"limit": 0}, {"limit": 501}, {"offset": -1}, {"sort": "random"}, {"group": "x"}, {"origin": "x"}, {"min_pay": -1}])
def test_a_page_that_makes_no_sense_is_refused(client, me, bad):
    assert client.get("/api/jobs", params=bad, headers=me).status_code == 422


@pytest.mark.parametrize(("pay", "rupees"), [
    (None, 0), ({}, 0),
    ({"min": 1_000_000, "max": 2_000_000, "currency": "INR", "period": "year"}, 1_500_000),
    ({"min": None, "max": 2_500_000, "currency": "INR", "period": "year"}, 2_500_000),  # "up to 25 LPA"
    ({"min": 30_000, "max": 30_000, "currency": "INR", "period": "month"}, 360_000),
    ({"min": 50, "max": 50, "currency": "USD", "period": "hour"}, 50 * 2080 * 85),
    ({"min": 5, "max": 9, "currency": "XYZ", "period": "year"}, 0),  # a currency it can't compare
])
def test_pay_in_any_currency_and_period_sorts_as_yearly_rupees(pay, rupees):
    assert yearly_inr(pay) == rupees
