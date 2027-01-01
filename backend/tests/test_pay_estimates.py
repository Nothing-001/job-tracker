"""An estimate is made next to what similar jobs really pay: which figures count, which are the closest, which jobs get an
estimate, and what you know yourself."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.llm import LLM, LLMLimitError, get_llm
from app.main import app
from app.models import JobPosting, StatedPay, User, utcnow
from app.services import pay_estimates as PE
from app.services.pay import Pay
from app.services.postings import keep_stated_pay
from app.services.sources import RawPosting
from app.user_settings import preferences_of

from .conftest import JobsAI, register
from .test_discovery import RECENT_MS, _mock, _prefs, _refresh

L = 100_000


@pytest.fixture
def me(client, db):
    h = register(client)
    _prefs(client, h, career_sites=["lever:acme"], use_adzuna=False, locations=["Noida"], level="fresher", min_score=50)
    client.post("/api/resumes", json={"name": "base", "content": "Python SQL backend"}, headers=h)
    return h, db.scalar(select(User))


def _stated(lo, hi, currency="INR", period="year", source="posting", by=""):
    return Pay(lo, hi, currency, period, source, by=by)


@pytest.fixture
def job(db, me):
    """Store a job: job("Software Engineer", "Acme", pay=…)."""
    def add(title, company="Acme", location="Noida, India", **kw):
        p = JobPosting(user_id=me[1].id, source="lever:acme", dedupe_key=f"{company}|{title}|{location}|{len(kw)}", title=title, company=company,
                       location=location, fetched_at=utcnow(), **{"keyword_score": 60.0, "description": "Python and SQL.", **kw})
        db.add(p)
        db.commit()
        return p
    return add


def _raw(title, text="CTC 18-24 LPA", company="Acme", location="Pune, India", **kw):
    return RawPosting("lever:acme", title, company, location, f"https://jobs.lever.co/{company}/{title}", text, **kw)


# ------------------------------------------------------------------ which figures count, and which are the closest
def test_the_closest_figures_come_first(db, me, job):
    job("Data Analyst", "Acme India", pay=_stated(6 * L, 9 * L))  # the same company, whatever the job
    job("Software Engineer", "Beta", pay=_stated(10 * L, 14 * L))
    job("Senior Software Engineer", "Gamma", pay=_stated(40 * L, 60 * L))  # it says no years, but it isn't for a fresher
    job("Software Engineer", "Delta", description="Python. 7+ years of experience.", pay=_stated(35 * L, 50 * L))
    job("Welding Engineer", "Epsilon", pay=_stated(3 * L, 5 * L))
    real = PE.RealFigures(db, me[1])
    fresher = [str(f) for f in real.beside(job("Software Engineer"))]
    assert fresher == ["Data Analyst at Acme India: 6 to 9 LPA", "Software Engineer at Beta: 10 to 14 LPA",
                       "Software Engineer at Delta, asks 7 years: 35 to 50 LPA", "Welding Engineer at Epsilon: 3 to 5 LPA",
                       "Senior Software Engineer at Gamma: 40 to 60 LPA"]
    senior = real.beside(job("Software Engineer", "Zeta", description="Python. 6+ years of experience."))
    assert {f.company for f in senior[:2]} == {"Delta", "Gamma"}


def test_only_real_pay_counts_in_rupees_and_each_job_once(db, me, job):
    for source in ("ai", "adzuna"):
        job(f"Software Engineer {source}", pay=_stated(10 * L, 12 * L, source=source))  # a guess would feed itself
    job("Software Engineer", "Austin Co", "Austin, TX", pay=_stated(150_000, 190_000, "USD"))
    job("Operations Intern", pay=_stated(9_000, 9_000, period="month"))  # says nothing about an engineer
    job("Founding Generalist", "Mine", pay=_stated(15 * L, 15 * L, source="you"))  # you know, whatever it's called
    keep_stated_pay(db, me[1], [_raw("Backend Engineer", location=city) for city in ("Pune, India", "Noida, India")], [])
    db.commit()
    job("Backend Engineer", pay=_stated(18 * L, 24 * L))  # the same job once more, stored
    assert sorted(str(f) for f in PE.RealFigures(db, me[1]).all) == ["Backend Engineer at Acme: 18 to 24 LPA", "Founding Generalist at Mine: 15 LPA"]


@pytest.mark.parametrize("internship", [
    {"title": "Software Engineering Intern"},
    {"title": "Software Engineering Trainee", "description": "Key technical areas for this internship include Python."},
])
def test_internships_are_compared_with_internships_and_priced_by_the_month(db, me, job, internship):
    for i in range(PE.ENOUGH):
        job("Software Engineer", f"Company {i}", pay=_stated(40 * L, 60 * L))  # beside these, what an internship pays would seem far-fetched
    job("Backend Intern", "Beta", pay=_stated(None, 50_000, period="month"))
    intern = job(**internship)
    ai = JobsAI()
    assert PE.estimate(db, me[1], ai, [intern]) == 1
    assert "- Backend Intern at Beta: up to 6 LPA" in ai.calls[0] and "40 to 60 LPA" not in ai.calls[0]
    assert (intern.pay.min, intern.pay.max, intern.pay.period) == (67_000, 100_000, "month")  # 8 to 12 lakhs over a year


def test_the_stipend_of_an_internship_that_only_its_text_names_is_no_jobs_pay(db, me, job):
    """Aftershoot's "Machine Learning Trainee" at 25,000 a month was kept as a job that pays 3 lakhs a year (29 Dec 2026)."""
    text, stipend = "Key technical areas for this internship include Python. ", _stated(25_000, 25_000, period="month")
    keep_stated_pay(db, me[1], [_raw("ML Trainee", text + "Stipend: INR 25,000 per month"), _raw("ML Engineer", "CTC 10-12 LPA")], [])
    assert list(db.scalars(select(StatedPay.title))) == ["ML Engineer"]  # of the other, only the title would be known
    db.add(StatedPay(user_id=me[1].id, key="kept by an earlier check", company="Aftershoot", title="ML Trainee", pay=stipend))
    trainee = job("ML Trainee", "Aftershoot", description=text, pay=stipend)
    real = PE.RealFigures(db, me[1])
    assert [str(f) for f in real.beside(job("ML Engineer", "Zeta"))] == ["ML Engineer at Acme: 10 to 12 LPA"]
    assert [str(f) for f in real.beside(trainee)] == ["ML Trainee at Aftershoot: 3 LPA"]


# ------------------------------------------------------------------ a check keeps what jobs pay
def test_a_check_keeps_pay_from_jobs_you_never_see(client, db, me, monkeypatch):
    texts = {"Senior Software Engineer": "5+ years of experience. CTC 30-45 LPA", "Software Engineer": "Python.", "Account Executive": "CTC 10-12 LPA"}

    def site(request):
        if request.url.host != "api.lever.co":
            return httpx.Response(404)
        return httpx.Response(200, json=[{"id": str(i), "text": t, "hostedUrl": f"https://jobs.lever.co/acme/{i}", "createdAt": RECENT_MS,
                                          "categories": {"location": "Noida, India"}, "descriptionPlain": d} for i, (t, d) in enumerate(texts.items())])

    _mock(monkeypatch, site)
    ai = JobsAI()
    app.dependency_overrides[get_llm] = lambda: ai
    _refresh(client, me[0])
    [kept] = db.scalars(select(StatedPay))  # the senior job doesn't fit the search and isn't stored; the sales job isn't engineering
    assert (kept.title, kept.years, kept.pay.min, kept.pay.max) == ("Senior Software Engineer", 5, 30 * L, 45 * L)
    [shown] = client.get("/api/jobs", headers=me[0]).json()["items"]
    assert shown["title"] == "Software Engineer" and "medium confidence" in shown["pay"]["rests_on"]  # its own company's pay is known
    assert "- Senior Software Engineer at Acme, asks 5 years: 30 to 45 LPA" in ai.calls[-1]


def test_which_pay_a_check_keeps(db, me):
    user = me[1]
    raws = [_raw("Backend Engineer"), _raw("Backend Engineer", location="Austin, TX"), _raw("Platform Engineer", "Great pay"),
            _raw("Data Engineer", "$120K-$150K salary"), _raw("Sales Engineer"), _raw("Firmware Engineer", location="3 Locations", india_checked=True),
            _raw("ML Engineer", "Python", pay=Pay(9 * L, 9 * L, "INR", "year", "adzuna")), _raw(None), _raw("Nameless Engineer", company=None)]
    keep_stated_pay(db, user, raws, ["software engineer"])
    db.commit()
    assert sorted(db.scalars(select(StatedPay.title))) == ["Backend Engineer", "Firmware Engineer", "Nameless Engineer"]

    # Seen again with another figure: the newest counts. A year after it was last seen it goes.
    for old in db.scalars(select(StatedPay).where(StatedPay.title != "Backend Engineer")):
        old.seen_at = utcnow() - timedelta(days=366)
    db.commit()
    keep_stated_pay(db, user, [_raw("Backend Engineer", "CTC 20-26 LPA. 2+ years of experience")], [])
    db.commit()
    [row] = db.scalars(select(StatedPay))
    assert (row.title, row.years, row.pay.min) == ("Backend Engineer", 2, 20 * L)


# ------------------------------------------------------------------ the estimate
def test_what_the_ai_is_told_and_what_becomes_of_its_answer(db, me, job):
    job("Software Engineer I", pay=_stated(18 * L, 24 * L))
    job("Software Engineer (Payments) - Night Shift", "Beta", pay=_stated(10 * L, 10 * L))
    target = job("Software Engineer", description="Build services. 1+ years of experience.")
    ai = JobsAI()
    assert PE.estimate(db, me[1], ai, [target]) == 1
    asked = ai.calls[0]
    assert "Stated experience: 1+ years" in asked and "<candidate_level>\nfresher" in asked
    assert "- Software Engineer I at Acme: 18 to 24 LPA\n- Software Engineer (Payments) - Night Shift at Beta: 10 LPA" in asked
    assert target.pay == Pay(8 * L, 12 * L, "INR", "year", "ai", "medium", by="anthropic_api",
                             note="AI estimate: fresher, next to Acme's known pay: Software Engineer I, 18 to 24 LPA")
    elsewhere = job("Software Engineer", "Zeta")
    PE.estimate(db, me[1], ai, [elsewhere])
    assert (elsewhere.pay.confidence, elsewhere.pay.note) == ("low", "AI estimate: fresher, next to other companies' known pay")


@pytest.mark.parametrize(("low", "high", "kept"), [(9, 14, True), (90, 140, False), (1.1, 1.5, False), (None, None, False), (5, 50, False)])
def test_an_answer_far_from_what_real_jobs_pay_is_dropped(db, me, job, low, high, kept):
    """A slipped zero, say. Until enough real figures at that level are known, nothing is called far-fetched."""
    class Says(JobsAI):
        def pay(self, job):
            return {"level": "fresher", "lpa_low": low, "lpa_high": high}

    target = job("Software Engineer", "Zeta")
    few = low is not None and high < 6 * low
    assert PE.estimate(db, me[1], Says(), [target]) == few
    target.pay = None
    for i in range(PE.ENOUGH):
        job("Software Engineer", f"Company {i}", pay=_stated((6 + i) * L, (10 + i) * L))
    job("Principal Engineer", "Top", pay=_stated(90 * L, 140 * L))  # not at this level
    assert PE.estimate(db, me[1], Says(), [target]) == kept and bool(target.pay) == kept


def test_a_check_prices_the_jobs_you_are_likely_to_open(db, me, job, monkeypatch):
    monkeypatch.setattr(PE, "BATCH", 2)
    monkeypatch.setattr(PE, "PER_CHECK", 5)
    saved = job("Saved Engineer", status="saved", keyword_score=5.0)
    good = [job(f"Engineer, Team {t}", "Beta", keyword_score=90.0 - n) for n, t in enumerate("ABCDEF")]
    job("Weak Engineer", "Gamma", keyword_score=20.0)  # below the minimum score
    job("Paid Engineer", "Delta", keyword_score=99.0, pay=_stated(9 * L, 9 * L))
    job("Closed Engineer", "Delta", status="saved", closed_at=utcnow())
    ai, prefs, steps = JobsAI(), preferences_of(db, me[1]), []
    PE.estimate_waiting(db, me[1], ai, prefs, lambda *step: steps.append(step))
    assert ai.about("pay") == [[saved.id, good[0].id], [good[1].id, good[2].id], [good[3].id]]  # best first, five at most
    assert steps == [("Estimating the pay of 5 jobs", n, 5) for n in (0, 2, 4)]
    PE.estimate_waiting(db, me[1], ai, prefs, lambda *step: None)
    assert ai.about("pay")[3:] == [[good[4].id, good[5].id]]  # the rest next time, and nothing twice
    # Now Beta states what it pays somewhere: its estimates were made without knowing, so they're made again, once.
    keep_stated_pay(db, me[1], [_raw("Data Engineer", company="Beta")], [])
    db.commit()
    for _ in range(3):
        PE.estimate_waiting(db, me[1], ai, prefs, lambda *step: None)
    assert sorted(i for ids in ai.about("pay")[4:] for i in ids) == [p.id for p in good]
    assert {p.pay.confidence for p in good} == {"medium"} and saved.pay.confidence == "low"


def test_a_job_with_no_pay_comes_before_an_estimate_made_again(db, me, job, monkeypatch):
    """On 1 Jan 2027 a new list of what companies pay had 50 estimates made again. They took 30 of the check's 36 places, and the phone was
    told of a new match without its pay."""
    monkeypatch.setattr(PE, "PER_CHECK", 2)
    known = [job(f"Engineer, Team {t}", "Beta", keyword_score=90.0 - n, pay=Pay(9 * L, 12 * L, "INR", "year", "ai", "low")) for n, t in enumerate("AB")]
    keep_stated_pay(db, me[1], [_raw("Data Engineer", company="Beta")], [])  # those two were made without knowing this
    new = job("Engineer", "Zeta", keyword_score=50.0)
    ai = JobsAI()
    PE.estimate_waiting(db, me[1], ai, preferences_of(db, me[1]), lambda *step: None)
    assert ai.about("pay") == [[new.id, known[0].id]]


class Backup(JobsAI):
    name, label = "groq", "Groq"


def test_a_backup_prices_next_to_claudes_estimates_and_claude_does_it_again(client, db, me, job):
    """On its own a free model is far off. Kept to the scale of what Claude made of similar jobs, it isn't."""
    job("Data Engineer", "Beta", pay=_stated(9 * L, 13 * L))
    by_claude = job("Software Engineer, Maps", "Gamma", pay=_stated(14 * L, 20 * L, source="ai", by="claude_code"))
    before = job("Software Engineer, Ads", "Delta", pay=_stated(10 * L, 15 * L, source="ai"))  # today's: Claude's, though it doesn't say
    job("Software Engineer, Cloud", "Epsilon", pay=_stated(90 * L, 95 * L, source="ai", by="groq"))
    p, prefs, backup, claude = job("Software Engineer", "Zeta", keyword_score=90.0), preferences_of(db, me[1]), Backup(), JobsAI()
    PE.estimate(db, me[1], backup, [p])
    asked = backup.calls[0]
    assert "- Data Engineer at Beta: 9 to 13 LPA\nCareful estimates made earlier for the jobs most like it:\n" in asked
    assert "- Software Engineer, Maps at Gamma: 14 to 20 LPA" in asked and "- Software Engineer, Ads at Delta: 10 to 15 LPA" in asked
    assert "Epsilon" not in asked  # another backup's: they'd only repeat each other
    assert (p.pay.source, p.pay.by, p.pay.confidence) == ("ai", "groq", "low")

    PE.estimate_waiting(db, me[1], Backup(), prefs, lambda *step: None)  # Claude is still away: it stays
    assert p.pay.by == "groq"
    PE.estimate_waiting(db, me[1], claude, prefs, lambda *step: None)
    assert p.pay.by == "anthropic_api" and by_claude.id not in claude.about("pay")[0] and before.id not in claude.about("pay")[0]
    assert "Careful estimates" not in claude.calls[0]  # Claude goes by real figures only


def test_the_backups_take_over_when_claude_reaches_its_limit(db, me, job):
    class Away(JobsAI):
        def complete_json(self, system, prompt, schema, **kw):
            raise LLMLimitError("weekly limit", 9e9)

    job("Software Engineer, Maps", "Gamma", pay=_stated(14 * L, 20 * L, source="ai"))
    p, backup = job("Software Engineer", "Zeta"), Backup()
    assert PE.estimate(db, me[1], LLM([Away(), backup]), [p]) == 1
    assert p.pay.by == "groq" and "Careful estimates" in backup.calls[0]


# ------------------------------------------------------------------ what you know
def test_pay_you_enter_counts_as_real_and_the_companys_other_jobs_are_estimated_again(client, db, me, job):
    h, user = me
    p, sister, other = job("Software Engineer"), job("Data Engineer", "Acme Ltd"), job("Software Engineer", "Beta")
    guess = _stated(5 * L, 7 * L, source="ai")
    p.pay, sister.pay, other.pay = guess, guess, guess
    db.commit()
    got = client.put(f"/api/jobs/{p.id}/pay", json={"text": " 18-22 LPA "}, headers=h).json()["pay"]
    assert (got["words"], got["estimate"], got["source"], got["note"]) == ("₹18–22 LPA", None, "you", "You entered “18-22 LPA”")
    db.expire_all()
    mine = p.pay
    assert (mine.min, mine.max) == (18 * L, 22 * L) and sister.pay is None and other.pay == guess
    ai = JobsAI()
    app.dependency_overrides[get_llm] = lambda: ai
    client.post(f"/api/jobs/{sister.id}/pay", headers=h)
    assert "- Software Engineer at Acme: 18 to 22 LPA" in ai.calls[0]
    assert client.post(f"/api/jobs/{p.id}/pay", headers=h).json()["pay"] == got and len(ai.calls) == 1  # yours is never estimated away

    assert client.put(f"/api/jobs/{p.id}/pay", json={"text": "a lot"}, headers=h).status_code == 422
    db.expire_all()
    assert p.pay == mine and sister.pay.source == "ai"  # what can't be read changes nothing
    assert client.put(f"/api/jobs/{p.id}/pay", json={"text": ""}, headers=h).json()["pay"] is None
    db.expire_all()
    assert sister.pay is None  # it rested on the figure you took back


def test_pay_you_enter_while_the_ai_is_asked_counts_for_more_than_its_answer(client, db, me, job):
    p, other = job("Software Engineer"), job("Data Engineer")

    class Slow(JobsAI):
        def complete_json(self, system, prompt, schema, **kw):
            assert client.put(f"/api/jobs/{p.id}/pay", json={"text": "20 LPA"}, headers=me[0]).status_code == 200
            return super().complete_json(system, prompt, schema, **kw)

    PE.estimate_waiting(db, me[1], Slow(), preferences_of(db, me[1]), lambda *step: None)
    db.expire_all()
    assert (p.pay.source, p.pay.max, other.pay.source) == ("you", 20 * L, "ai")


def test_pay_the_posting_states_stays(client, db, me, job):
    p = job("Software Engineer", pay=_stated(18 * L, 24 * L))
    r = client.put(f"/api/jobs/{p.id}/pay", json={"text": "30 LPA"}, headers=me[0])
    assert r.status_code == 422 and "states its pay" in r.json()["detail"]
