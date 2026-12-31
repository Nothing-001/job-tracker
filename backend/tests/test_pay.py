"""Pay ranges: read from what postings state, otherwise a labelled estimate."""

import json

import httpx
import pytest
from sqlalchemy import select, text

from app.llm import get_llm
from app.main import app
from app.models import JobPosting, User
from app.services import sources as S
from app.services.pay import Pay, comes_before, in_short, make_pay, parse_pay, rests_on, typed_pay
from app.services.pay_estimates import RealFigures
from app.services.postings import add_postings, pay_of

from .conftest import JobsAI, register
from .test_discovery import RECENT, RECENT_MS, TERMS, _mock, _prefs, _refresh

L = 100_000  # one lakh


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CTC: 18-24 LPA", ("INR", 18 * L, 24 * L, "year")),
        ("₹ 8.5 - 12 LPA", ("INR", 8.5 * L, 12 * L, "year")),
        ("Stipend: ₹40-50k per month", ("INR", 40_000, 50_000, "month")),  # the k counts for both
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
        ("Salary / Package: 4 LPA 6.75 LPA Location: Pune", ("INR", 4 * L, 6.75 * L, "year")),  # a board that lost the dash
        ("Stipend between 20,000 and 30,000 per month", ("INR", 20_000, 30_000, "month")),
        # the same loss in ads found through Google: on 31 Dec 2026 seven of Kush's jobs showed the upper figure alone
        ("Salary: 5L7L a year", ("INR", 5 * L, 7 * L, "year")),
        ("Rs.3.5L7.5L a year", ("INR", 3.5 * L, 7.5 * L, "year")),
        ("CTC 4LPA6.75LPA", ("INR", 4 * L, 6.75 * L, "year")),
        ("Stipend: 20K30K a month", ("INR", 20_000, 30_000, "month")),
        ("Salary: 40,000  60,000 per month", ("INR", 40_000, 60_000, "month")),
        ("Salary: ₹40,000₹60,000 a month", ("INR", 40_000, 60_000, "month")),
        # nothing was lost here: a range or a figure said twice, one long number, a smaller amount behind a bigger one
        ("CTC: 5,00,000 - 6,00,000   5,00,000 - 6,00,000 /year", ("INR", 5 * L, 6 * L, "year")),
        ("CTC: 2,80,000   2,80,000 /year", ("INR", 2.8 * L, 2.8 * L, "year")),
        ("Salary 1,482,000 per annum", ("INR", 14.82 * L, 14.82 * L, "year")),
        ("CTC: ₹12L ₹3L joining bonus", ("INR", 12 * L, 12 * L, "year")),
        ("Stipend: 25,000  40,000 students trained so far", ("INR", 25_000, 25_000, "month")),
        ("8 years and 12 LPA", ("INR", 12 * L, 12 * L, "year")),
        # from real postings
        ("Base Pay Range  €63.000—€90.000 EUR", ("EUR", 63_000, 90_000, "year")),
        ("Annual base salary range (excluding equity and bonus):  €67.000—€67.000 EUR", ("EUR", 67_000, 67_000, "year")),
        ("Total compensation of up to approximately $1,000,000, including base salary and equity", ("USD", None, 1_000_000, "year")),
        ("This will increase to a max limit of Rs. 12.5k/month.", ("INR", None, 12_500, "month")),
        ("Compensation: €46,560 - €58,200 per year", ("EUR", 46_560, 58_200, "year")),
        ("3-month contract, $3,000-6,000/month", ("USD", 3_000, 6_000, "month")),
        ("Work Location: In person\n\nCompensation: 10,051.00 - 15,567.00 per month", ("INR", 10_051, 15_567, "month")),
        ("Salary: 50000.00 - 120000.00 per month", ("INR", 50_000, 120_000, "month")),  # read as 6 lakhs a year at most, it would score 10
        ("Stipend: 25,000. 10 seats", ("INR", 25_000, 25_000, "month")),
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
        "Salary negotiable. You'll tune L1L2L caches",
        "Bottles of 1L 2L",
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


@pytest.mark.parametrize(("text", "expected"), [
    ("18-22 LPA", (18 * L, 22 * L, "INR", "year")),
    ("18 - 22", (18 * L, 22 * L, "INR", "year")),  # numbers alone are lakhs a year
    ("7.5", (7.5 * L, 7.5 * L, "INR", "year")),
    ("up to 25 lakhs", (None, 25 * L, "INR", "year")),
    ("6.5L", (6.5 * L, 6.5 * L, "INR", "year")),
    ("40k a month", (40_000, 40_000, "INR", "month")),  # no currency: rupees
    ("40,000 - 50,000 per month", (40_000, 50_000, "INR", "month")),
    ("1200000", (12 * L, 12 * L, "INR", "year")),
    ("$120-150k", (120_000, 150_000, "USD", "year")),
    ("about right", None), ("3 to 300", None), ("", None),
])
def test_pay_you_type_is_read_as_you_mean_it(text, expected):
    pay = typed_pay(text)
    assert (pay and (pay.min, pay.max, pay.currency, pay.period)) == expected
    assert pay is None or (pay.source, pay.confidence, pay.note) == ("you", "high", f"You entered “{text}”")


@pytest.mark.parametrize(("pay", "words"), [
    ((1_800_000, 2_400_000, "INR", "year"), "₹18–24 LPA"), ((1_250_000, 1_250_000, "INR", "year"), "₹12.5 LPA"),
    ((40_000, 60_000, "INR", "month"), "₹40k–60k/month"), ((90_000, 125_000, "INR", "month"), "₹90k–1.3L/month"),
    ((120_000, 150_000, "USD", "year"), "$120k–150k/yr"), ((900_000, 1_200_000, "USD", "year"), "$900k–1.2M/yr"),
    ((20, 25, "USD", "hour"), "$20–25/hr"), ((3000, 3000, "AED", "month"), "AED 3k/month"),
    ((None, 2_500_000, "INR", "year", "posting", "high", "", True), "up to ₹25 LPA"),
    ((550_000, 650_000, "INR", "year", "listing", "medium"), "₹5.5–6.5 LPA"),
    ((800_000, 1_200_000, "INR", "year", "ai", "low"), "≈ ₹8–12 LPA AI est."),
    ((800_000, 800_000, "INR", "year", "adzuna", "low"), "≈ ₹8 LPA Adzuna est."), ((600_000, 600_000, "INR", "year", "you"), "₹6 LPA"),
])
def test_pay_in_a_few_words(pay, words):
    """In a notification, and on a job's row, which gets the same words in parts."""
    assert in_short(make_pay(*pay)) == words


@pytest.mark.parametrize(("pay", "says"), [
    (("ai", "low", "AI estimate: fresher, next to Acme's known pay"), "Pay is the AI's estimate, low confidence: fresher, next to Acme's known pay"),
    (("ai", "medium"), "Pay is the AI's estimate, medium confidence"), (("adzuna", "low", "Adzuna's own prediction"), "Pay is Adzuna's estimate, low confidence"),
    (("listing", "medium", "Stated on shine.com: “5L”"), "Pay is stated on shine.com: “5L”. The posting itself doesn't say."),
    (("posting", "medium", "Stated in the posting: “estimated 5 LPA”"), ""), (("you", "high", "You entered “5 LPA”"), ""),
])
def test_the_details_say_what_a_pay_rests_on_unless_the_posting_does_or_you(pay, says):
    assert rests_on(make_pay(5 * L, 5 * L, "INR", "year", *pay)) == says


GOOGLE = make_pay(6 * L, 9 * L, "INR", "year", note="Stated in the posting: “₹6L–₹9L”")
LEADS, SURE, THEIRS = "https://www.jobleads.com/in/job/1", ("posting", "high", "Stated in the posting: “12 LPA”"), ("listing", "medium", "Stated on jobleads.com: “₹6L–₹9L”")


@pytest.mark.parametrize(("raw", "says"), [
    # A site that only lists a job filled in the salary field itself. So the text comes first, and that figure is only the site's.
    ({"source": "serpapi", "url": LEADS, "pay": GOOGLE}, THEIRS), ({"source": "serpapi", "url": LEADS, "pay": GOOGLE, "description": "CTC 12 LPA"}, SURE),
    ({"source": "serpapi", "url": LEADS, "pay": GOOGLE, "description": "CTC: 70,000 per month"}, ("posting", "high", GOOGLE.note)),  # borne out
    ({"source": "serpapi", "url": LEADS, "pay": GOOGLE, "description": "Estimated CTC: 6-9 LPA"}, ("posting", "medium", "Stated in the posting: “6-9 LPA”")),
    ({"source": "jsearch", "url": LEADS, "pay": make_pay(6 * L, 9 * L, "INR", "year", note="Stated in the ad")}, ("listing", "medium", "Stated on jobleads.com")),
    ({"source": "serpapi", "url": LEADS, "pay": None, "description": "CTC 12 LPA"}, SURE), ({"source": "serpapi", "url": LEADS}, None),
    # Where the link leads to the company, or the company's own platform sent it, the field is the company's. So it is on Himalayas.
    ({"source": "himalayas", "url": "https://himalayas.app/companies/acme/jobs/1", "pay": GOOGLE}, ("posting", "high", GOOGLE.note)),
    ({"source": "serpapi", "url": "https://boards.greenhouse.io/acme/jobs/1", "pay": GOOGLE}, ("posting", "high", GOOGLE.note)),
    ({"source": "serpapi", "url": "https://careers.acme.com/jobs/1", "pay": GOOGLE}, ("posting", "high", GOOGLE.note)),
    ({"source": "lever:acme", "url": "https://jobs.lever.co/acme/1", "pay": GOOGLE, "description": "CTC 12 LPA"}, ("posting", "high", GOOGLE.note)),
    # A prediction is neither's, and what the ad says itself comes before it.
    ({"source": "adzuna", "url": "https://www.adzuna.in/1", "pay": Pay(6 * L, 6 * L, "INR", "year", "adzuna", "low")}, ("adzuna", "low", "")),
    ({"source": "adzuna", "url": "https://www.adzuna.in/1", "pay": Pay(6 * L, 6 * L, "INR", "year", "adzuna", "low"), "description": "CTC 12 LPA"}, SURE),
])
def test_what_a_job_site_fills_in_isnt_what_the_posting_states(raw, says):
    pay = pay_of(S.RawPosting(title="Engineer", company="Acme", **raw))
    assert (pay and (pay.source, pay.confidence, pay.note)) == says


@pytest.mark.parametrize(("new", "takes_the_place_of"), [
    ("posting", {None, "ai", "listing"}), ("listing", {None, "ai"}), ("adzuna", {None}), ("ai", {None})])
def test_which_pay_takes_the_place_of_which(new, takes_the_place_of):
    def pay(source):
        return source and Pay(5 * L, 6 * L, "INR", "year", source)
    assert {old for old in (None, "posting", "you", "listing", "adzuna", "ai") if comes_before(pay(new), pay(old))} == takes_the_place_of


def test_a_job_that_only_a_job_site_prices_low_keeps_its_score(client, db):
    """The Qualcomm job left the list when Kush asked for 12 lakhs, by jobleads.com's figure. What the text says still counts, also when a
    later check brings it."""
    h = register(client)
    _prefs(client, h, career_sites=[], use_adzuna=False, locations=["Noida"], level="fresher", least_pay=12)
    me = db.scalar(select(User))
    ad = {"source": "serpapi", "title": "Campus Hire, Engineer", "company": "Qualcomm", "location": "Noida, India", "url": LEADS, "pay": GOOGLE}
    [job] = add_postings(db, me, [S.RawPosting(**ad, description="Python.")])
    job.ai_score = 85
    db.commit()

    def shown():
        [p] = client.get("/api/jobs", headers=h).json()["items"]
        return p["score"], p["not_for_you"], p["pay"]["words"], p["pay"]["estimate"], p["pay"]["rests_on"]
    assert shown() == (85, None, "₹6–9 LPA", None, "Pay is stated on jobleads.com: “₹6L–₹9L”. The posting itself doesn't say.")
    assert [f.amount for f in RealFigures(db, me).all] == ["6 to 9 LPA"]  # it still says something about what such jobs pay
    add_postings(db, me, [S.RawPosting(**ad, description="Python. CTC 7 LPA")])
    db.commit()
    assert shown()[:3] == (10, "Pays at most 7 lakhs a year; you want 12 or more", "₹7 LPA")


def test_a_pay_is_stored_as_it_always_was(client, db):
    """What reads the table without the app's classes, a migration say, finds the same names in it. `by` is only in an estimate that has one."""
    register(client)
    made = [make_pay(5 * L, 6 * L, "INR", "year", note="Stated in the posting"), Pay(None, 6 * L, "INR", "year", "ai", "low", by="groq"), None]
    db.add_all([JobPosting(user_id=db.scalar(select(User.id)), source="manual", dedupe_key=f"k{i}", title="Engineer", company="Acme", pay=p) for i, p in enumerate(made)])
    db.commit()
    raw = [json.loads(x) if isinstance(x, str) else x for x in db.execute(text("SELECT pay FROM job_postings ORDER BY dedupe_key")).scalars()]
    names = ["min", "max", "currency", "period", "source", "confidence", "note"]
    assert [x and sorted(x) for x in raw] == [sorted(names), sorted([*names, "by"]), None]
    db.expire_all()
    assert list(db.scalars(select(JobPosting.pay).order_by(JobPosting.dedupe_key))) == made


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


def test_discover_shows_stated_pay_and_ai_estimates(client, monkeypatch):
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
    ai = JobsAI()
    app.dependency_overrides[get_llm] = lambda: ai
    try:
        h = register(client)
        client.post("/api/resumes", json={"name": "base", "content": "Python C++ PyTorch"}, headers=h)
        _prefs(client, h, use_adzuna=False, career_sites=["greenhouse:acme"], roles=["software engineer", "machine learning engineer"])
        _refresh(client, h)
        jobs = {j["title"]: j for j in client.get("/api/jobs", headers=h).json()["items"]}
        stated = jobs["Software Engineer, New Grad"]["pay"]
        assert stated == {"words": "₹18–24 LPA", "estimate": None, "note": "Stated in the posting: “18-24 LPA”", "rests_on": "", "source": "posting"}
        # The other is priced next to it, which makes the estimate a better one. Only it: the first says what it pays.
        jid = jobs["Machine Learning Engineer"]["id"]
        est = jobs["Machine Learning Engineer"]["pay"]
        beside = "fresher, next to Acme's known pay: Software Engineer, 18 to 24 LPA"
        assert est == {"words": "₹8–12 LPA", "estimate": "AI est.", "note": f"AI estimate: {beside}", "source": "ai",
                       "rests_on": f"Pay is the AI's estimate, medium confidence: {beside}"}
        assert ai.about("pay") == [[jid]]

        # on demand: an estimate for one posting; stated pay is returned untouched
        client.patch(f"/api/jobs/{jid}", json={"status": "saved"}, headers=h)
        again = client.post(f"/api/jobs/{jid}/pay", headers=h)
        assert again.status_code == 200 and again.json()["pay"]["source"] == "ai"
        sid = jobs["Software Engineer, New Grad"]["id"]
        assert client.post(f"/api/jobs/{sid}/pay", headers=h).json()["pay"]["source"] == "posting"
    finally:
        app.dependency_overrides.pop(get_llm, None)


def test_estimate_endpoint_reports_when_the_ai_cant(client, db):
    class NoIdea(JobsAI):
        def pay(self, job):
            return {"level": "", "lpa_low": None, "lpa_high": None}

    h = register(client)
    jp = JobPosting(user_id=db.query(User).one().id, source="manual", dedupe_key="x|y|z", title="Engineer", company="Stealth startup")
    db.add(jp)
    db.commit()
    app.dependency_overrides[get_llm] = lambda: NoIdea()
    r = client.post(f"/api/jobs/{jp.id}/pay", headers=h)
    assert r.status_code == 422 and "couldn't make a reasonable estimate" in r.json()["detail"]


def test_a_later_check_fills_in_listed_pay(client, monkeypatch, db):
    """A posting stored without pay (or with only an AI guess) picks up the pay a platform lists on a later check."""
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
    _prefs(client, h, career_sites=["lever:beta"], use_adzuna=False)
    _refresh(client, h)
    first, second = sorted(db.query(JobPosting).all(), key=lambda j: j.title)
    assert first.pay is None and second.pay is None
    second.pay = Pay(900_000, 1_300_000, "INR", "year", "ai", "low", "AI estimate: guess")
    db.commit()

    salary["salaryRange"] = {"currency": "INR", "interval": "per-year-salary", "min": 1800000, "max": 2400000}
    _refresh(client, h)
    db.expire_all()
    for jp in (first, second):  # filled in, and the AI guess replaced by what's listed
        assert (jp.pay.min, jp.pay.max, jp.pay.source) == (18 * L, 24 * L, "posting")
    assert db.query(JobPosting).count() == 2  # still the same two postings
