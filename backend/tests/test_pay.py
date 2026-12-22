"""Pay ranges: read from what postings state, otherwise a labelled estimate."""

import re

import httpx
import pytest

from app import ai_models as M
from app.services import sources as S
from app.services.pay import from_ai, make_pay, parse_pay

from .conftest import FakeLLM, register
from .test_discovery import RECENT, RECENT_MS, TERMS, _mock, _prefs, _refresh

L = 100_000  # one lakh


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CTC: 18-24 LPA", ("INR", 18 * L, 24 * L, "year")),
        ("₹ 8.5 - 12 LPA", ("INR", 8.5 * L, 12 * L, "year")),
        ("Compensation ₹12,00,000 - ₹18,00,000 per annum", ("INR", 12 * L, 18 * L, "year")),
        ("Package: 8 Lakhs per annum", ("INR", 8 * L, 8 * L, "year")),
        ("Salary up to 25 LPA", ("INR", None, 25 * L, "year")),
        ("Annual CTC of INR 2200000", ("INR", 22 * L, 22 * L, "year")),
        ("salary 6,00,000 INR", ("INR", 6 * L, 6 * L, "year")),
        ("Compensation: 1.2 Cr", ("INR", 120 * L, 120 * L, "year")),
        ("Stipend: ₹50,000/month", ("INR", 50_000, 50_000, "month")),
        ("Stipend of 40k-60k per month", ("INR", 40_000, 60_000, "month")),
        ("Salary: ₹40k - ₹60k", ("INR", 40_000, 60_000, "month")),
        ("Salary: Rs. 25000 - 35000 per month", ("INR", 25_000, 35_000, "month")),
        ("Stipend: 30,000 - 40,000 INR per month", ("INR", 30_000, 40_000, "month")),
        ("stipend 25000", ("INR", 25_000, 25_000, "month")),
        ("Base salary range: $120,000 - $150,000", ("USD", 120_000, 150_000, "year")),
        ("The pay range is $120K–$160K", ("USD", 120_000, 160_000, "year")),
        ("Pay: $50-$70/hr", ("USD", 50, 70, "hour")),
        ("6-10 Lacs P.A.", ("INR", 6 * L, 10 * L, "year")),  # Naukri's format
        ("₹10L - ₹14L", ("INR", 10 * L, 14 * L, "year")),
        ("CTC: ₹6.5L", ("INR", 6.5 * L, 6.5 * L, "year")),
        ("6.5 L/yr", ("INR", 6.5 * L, 6.5 * L, "year")),
        ("between 8 and 12 LPA", ("INR", 8 * L, 12 * L, "year")),
        ("Stipend between 20,000 and 30,000 per month", ("INR", 20_000, 30_000, "month")),
        ("8 years and 12 LPA", ("INR", 12 * L, 12 * L, "year")),
        # from real postings
        ("Base Pay Range  €63.000—€90.000 EUR", ("EUR", 63_000, 90_000, "year")),
        ("Annual base salary range (excluding equity and bonus):  €67.000—€67.000 EUR", ("EUR", 67_000, 67_000, "year")),
        ("Total compensation of up to approximately $1,000,000, including base salary and equity", ("USD", None, 1_000_000, "year")),
        ("This will increase to a max limit of Rs. 12.5k/month.", ("INR", None, 12_500, "month")),
        ("Compensation: €46,560 - €58,200 per year", ("EUR", 46_560, 58_200, "year")),
        ("3-month contract, $3,000-6,000/month", ("USD", 3_000, 6_000, "month")),
        # pay stated after a benefit still counts; the benefit itself doesn't
        ("Joining bonus of 2 lakhs and CTC 18 LPA", ("INR", 18 * L, 18 * L, "year")),
        ("Package of 12 LPA plus ₹2,00,000 relocation", ("INR", 12 * L, 12 * L, "year")),
        ("CTC of 12 LPA. Stipend during training ₹30,000/month", ("INR", 12 * L, 12 * L, "year")),
    ],
)
def test_reads_stated_pay(text, expected):
    pay = parse_pay(text)
    assert pay is not None, text
    assert (pay.currency, pay.min, pay.max, pay.period) == expected
    assert pay.source == "posting" and pay.confidence == "high" and pay.note.startswith("Stated in the posting")


@pytest.mark.parametrize(
    "text",
    [
        "We need 2-4 years of experience and 5+ years of growth",
        "Health insurance cover of 5 lakhs for your family",
        "₹3,00,000 joining bonus",
        "Our database of 10,000 customers",
        "Raised $50M in funding",
        "a ₹10,000 crore company",
        "Batch: 2025, 2026 graduates; salary negotiable",
        "We serve 25000 schools; CTC as per industry",
        "Team of 12 L",
        "Most recently valued at $2B, Zeta counts Softbank amongst its investors",
        "teams that drive approximately $5.3B in Contract Value (CV)",
        "What you will get: Competitive salary, generous paid time off",
        "between 2 and 4 years of experience",
        "Not disclosed",
        "",
    ],
)
def test_ignores_figures_that_are_not_pay(text):
    assert parse_pay(text) is None


def test_ranges_are_sanity_checked():
    assert make_pay(24 * L, 18 * L, "INR", "year").min == 18 * L  # reversed bounds are swapped
    assert make_pay(5000, 5000, "INR", "year") is None  # ₹5,000 a year is a parsing accident
    assert make_pay(3 * L, 40 * L, "INR", "year") is None  # 13x spread: not a real range
    assert make_pay(10, 20, "INR", "fortnight") is None  # unknown period
    assert make_pay(None, None, "INR", "year") is None


def test_ai_estimates_are_capped_and_optional():
    est = from_ai(M.PayFields(pay_min=18 * L, pay_max=26 * L, pay_currency="INR", pay_period="year",
                              pay_confidence="high", pay_basis="big-tech new-grad packages"))
    assert est.source == "ai" and est.confidence == "low"  # "high" isn't allowed for an estimate
    est = from_ai(M.PayFields(pay_min=18 * L, pay_max=26 * L, pay_currency="INR", pay_period="year",
                              pay_confidence="medium", pay_basis="widely reported"))
    assert est.confidence == "medium" and est.note == "AI estimate: widely reported"
    assert from_ai(M.PayFields(pay_period="none")) is None
    assert from_ai(M.PayFields(pay_min=2, pay_max=3, pay_currency="INR", pay_period="year")) is None  # nonsense units


def test_platform_salary_fields(monkeypatch, settings):
    settings(adzuna_app_id="aid", adzuna_app_key="akey", jooble_api_key="jkey", jooble_host="in.jooble.org")

    def handler(request):
        url = str(request.url)
        if url.startswith("https://api.lever.co/v0/postings/beta"):
            return httpx.Response(200, json=[
                {"id": "L1", "text": "SDE", "hostedUrl": "https://jobs.lever.co/beta/L1", "categories": {"location": "Noida"},
                 "createdAt": RECENT_MS, "salaryRange": {"currency": "INR", "interval": "per-year-salary", "min": 1800000, "max": 2400000}},
                {"id": "L2", "text": "ML Intern", "hostedUrl": "https://jobs.lever.co/beta/L2", "categories": {"location": "Noida"},
                 "createdAt": RECENT_MS, "salaryDescriptionPlain": "Stipend: ₹60,000 per month"},
            ])
        if url.startswith("https://api.ashbyhq.com/posting-api/job-board/gamma"):
            assert request.url.params["includeCompensation"] == "true"
            return httpx.Response(200, json={"jobs": [
                {"id": "a1", "title": "AI Engineer", "location": "Bengaluru", "jobUrl": "https://jobs.ashbyhq.com/gamma/a1",
                 "publishedAt": RECENT, "compensation": {"compensationTierSummary": "₹30L – ₹45L",
                 "summaryComponents": [{"compensationType": "EquityPercentage", "interval": "NONE", "minValue": 0.1, "maxValue": 0.2},
                                       {"compensationType": "Salary", "interval": "1 YEAR", "currencyCode": "INR",
                                        "minValue": 3000000, "maxValue": 4500000}]}},
            ]})
        if url.startswith("https://api.adzuna.com/"):
            return httpx.Response(200, json={"results": [
                {"id": 1, "title": "Developer", "redirect_url": "https://adzuna.in/1", "salary_min": 600000, "salary_max": 900000,
                 "salary_is_predicted": "1", "description": "Java", "created": RECENT},
                {"id": 2, "title": "Data Analyst", "redirect_url": "https://adzuna.in/2", "salary_min": 500000, "salary_max": 700000,
                 "salary_is_predicted": "0", "description": "SQL", "created": RECENT}]})
        if request.url.host == "in.jooble.org":
            return httpx.Response(200, json={"jobs": [{"id": 5, "title": "Backend Intern", "link": "https://jooble.org/5",
                                                       "salary": "₹25,000 - ₹35,000 a month", "snippet": "Go", "updated": RECENT}]})
        if url.startswith("https://himalayas.app/jobs/api/search"):
            return httpx.Response(200, json={"jobs": [{"guid": "h1", "title": "ML Engineer", "companyName": "Remote Co",
                                                       "applicationLink": "https://himalayas.app/h1", "minSalary": 90000,
                                                       "maxSalary": 120000, "currency": "USD", "salaryPeriod": "annual",
                                                       "locationRestrictions": [], "pubDate": 1795000000}]})
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    sr, text = S.fetch_lever("beta", "Beta")
    assert (sr.pay.min, sr.pay.max, sr.pay.period) == (18 * L, 24 * L, "year") and sr.pay.source == "posting"
    assert (text.pay.min, text.pay.period) == (60_000, "month")
    [ashby] = S.fetch_ashby("gamma", "Gamma")
    assert (ashby.pay.currency, ashby.pay.min, ashby.pay.max) == ("INR", 30 * L, 45 * L)
    predicted, stated = S.fetch_adzuna(TERMS)[:2]
    assert predicted.pay.source == "adzuna" and predicted.pay.confidence == "low"
    assert stated.pay.source == "posting" and stated.pay.confidence == "high"
    [jooble] = S.fetch_jooble(TERMS)[:1]
    assert (jooble.pay.min, jooble.pay.max, jooble.pay.period) == (25_000, 35_000, "month")
    [him] = S.fetch_himalayas(TERMS)
    assert (him.pay.currency, him.pay.max, him.pay.period) == ("USD", 120_000, "year")


class PayAI(FakeLLM):
    """Scores jobs and estimates pay: 22-30 LPA, medium confidence, for every job."""

    def complete_json(self, system, prompt, schema, **kw):
        self.calls.append(prompt)
        est = {"pay_min": 2200000, "pay_max": 3000000, "pay_currency": "INR", "pay_period": "year",
               "pay_confidence": "medium", "pay_basis": "new-grad SDE packages at similar companies"}
        if "jobs" in schema["properties"]:
            ids = re.findall(r"job id=(\d+)", prompt)
            return {"jobs": [{"id": i, "score": 80, "summary": "Good", "reasons": [], "gaps": [], **est} for i in ids]}
        if "pay_period" in schema["properties"]:
            return est
        return super().complete_json(system, prompt, schema)


def test_discover_shows_stated_pay_and_ai_estimates(client, monkeypatch):
    from app.llm import get_llm
    from app.main import app

    def handler(request):
        url = str(request.url)
        if url.startswith("https://boards-api.greenhouse.io/v1/boards/acme/jobs"):
            return httpx.Response(200, json={"jobs": [
                {"id": 1, "title": "Software Engineer, New Grad", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                 "location": {"name": "Noida, India"}, "updated_at": RECENT,
                 "content": "&lt;p&gt;Python, C++. CTC: 18-24 LPA&lt;/p&gt;"},
                {"id": 2, "title": "Machine Learning Engineer", "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
                 "location": {"name": "Noida, India"}, "updated_at": RECENT, "content": "&lt;p&gt;PyTorch, Python&lt;/p&gt;"},
            ]})
        if url.startswith("https://boards-api.greenhouse.io/v1/boards/acme"):
            return httpx.Response(200, json={"name": "Acme"})
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    ai = PayAI()
    app.dependency_overrides[get_llm] = lambda: ai
    try:
        h = register(client)
        client.post("/api/resumes", json={"name": "base", "content": "Python C++ PyTorch"}, headers=h)
        _prefs(client, h, use_adzuna=False, lever_sites=[], roles=["software engineer", "machine learning engineer"])
        _refresh(client, h)
        jobs = {j["title"]: j for j in client.get("/api/jobs", headers=h).json()["items"]}
        stated = jobs["Software Engineer, New Grad"]["pay"]
        assert (stated["min"], stated["max"], stated["source"]) == (18 * L, 24 * L, "posting")  # the AI never overrides it
        est = jobs["Machine Learning Engineer"]["pay"]
        assert est["source"] == "ai" and est["confidence"] == "medium" and est["note"].startswith("AI estimate")
        assert "pay_period" in ai.calls[0] or "pay:" in ai.calls[0]  # pay rides along with match scoring

        # on demand: an estimate for one posting; stated pay is returned untouched
        jid = jobs["Machine Learning Engineer"]["id"]
        client.patch(f"/api/jobs/{jid}", json={"status": "saved"}, headers=h)
        again = client.post(f"/api/jobs/{jid}/pay", headers=h)
        assert again.status_code == 200 and again.json()["pay"]["source"] == "ai"
        sid = jobs["Software Engineer, New Grad"]["id"]
        assert client.post(f"/api/jobs/{sid}/pay", headers=h).json()["pay"]["source"] == "posting"
    finally:
        app.dependency_overrides.pop(get_llm, None)


def test_estimate_endpoint_reports_when_the_ai_cant(client, monkeypatch, db):
    from app.llm import get_llm
    from app.main import app
    from app.models import JobPosting, User

    class NoIdea(FakeLLM):
        def complete_json(self, system, prompt, schema, **kw):
            return {"pay_min": None, "pay_max": None, "pay_currency": "", "pay_period": "none", "pay_confidence": "low",
                    "pay_basis": ""}

    app.dependency_overrides[get_llm] = lambda: NoIdea()
    try:
        h = register(client)
        user = db.query(User).one()
        jp = JobPosting(user_id=user.id, source="manual", dedupe_key="x|y|z", title="Engineer", company="Stealth startup")
        db.add(jp)
        db.commit()
        r = client.post(f"/api/jobs/{jp.id}/pay", headers=h)
        assert r.status_code == 422 and "couldn't make a reasonable estimate" in r.json()["detail"]
    finally:
        app.dependency_overrides.pop(get_llm, None)


def test_a_later_check_fills_in_listed_pay(client, monkeypatch, db):
    """A posting stored without pay (or with only an AI guess) picks up the pay a platform lists on a later check."""
    from app.models import JobPosting

    salary = {}

    def handler(request):
        if str(request.url).startswith("https://api.lever.co/v0/postings/beta"):
            job = {"text": "Software Engineer", "categories": {"location": "Noida"}, "createdAt": RECENT_MS}
            return httpx.Response(200, json=[
                {**job, "id": "L1", "hostedUrl": "https://jobs.lever.co/beta/L1", **salary},
                {**job, "id": "L2", "text": "Software Engineer, Platform", "hostedUrl": "https://jobs.lever.co/beta/L2", **salary},
            ])
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    h = register(client)
    _prefs(client, h, greenhouse_boards=[], use_adzuna=False)
    _refresh(client, h)
    first, second = sorted(db.query(JobPosting).all(), key=lambda j: j.title)
    assert first.pay is None and second.pay is None
    second.pay = {"min": 900000, "max": 1300000, "currency": "INR", "period": "year", "source": "ai", "confidence": "low",
                  "note": "AI estimate: guess"}
    db.commit()

    salary["salaryRange"] = {"currency": "INR", "interval": "per-year-salary", "min": 1800000, "max": 2400000}
    _refresh(client, h)
    db.expire_all()
    for jp in (first, second):  # filled in, and the AI guess replaced by what's listed
        assert (jp.pay["min"], jp.pay["max"], jp.pay["source"]) == (18 * L, 24 * L, "posting")
    assert db.query(JobPosting).count() == 2  # still the same two postings


def test_upgrade_reads_pay_from_postings_stored_before(tmp_path):
    from sqlalchemy import text

    from app.db import Base, make_engine
    from app.migrate import upgrade_schema

    eng = make_engine(f"sqlite:///{tmp_path / 'old.db'}")
    Base.metadata.create_all(eng)
    with eng.begin() as c:  # a database from before pay was tracked, with two postings in it
        c.execute(text("ALTER TABLE job_postings DROP COLUMN pay"))
        c.execute(text("INSERT INTO users (id, email, name, password_hash, created_at) VALUES (1, 'a@b.co', 'A', 'x', '2026-11-01')"))
        for i, desc in enumerate(["Backend role. CTC: 18-24 LPA. Python.", "Backend role, no figures."], 1):
            c.execute(text("INSERT INTO job_postings (id, user_id, source, dedupe_key, title, company, description, status, "
                           "keyword_score, ai_reasons, ai_gaps, fetched_at) VALUES (:i, 1, 'manual', :k, 'SDE', 'Acme', :d, 'new', "
                           "0, '[]', '[]', '2026-11-01')"), {"i": i, "k": f"k{i}", "d": desc})
    assert "job_postings.pay" in upgrade_schema(eng)
    with eng.connect() as c:
        rows = dict(c.execute(text("SELECT id, pay FROM job_postings")).all())
    import json
    assert json.loads(rows[1])["min"] == 18 * L and rows[2] in (None, "null")
