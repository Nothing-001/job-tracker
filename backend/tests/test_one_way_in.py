"""However a job arrives, it's stored the same way, and wherever it's shown, it has the same score.

Importing a job, adding one to the pipeline and estimating its pay each used to do part of this on their own, and each
left something out: stated pay, the duplicate check by link, the limits on a long title, the points off for a city that
isn't yours."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.llm import get_llm
from app.main import app
from app.models import Application, Contact, JobPosting, ResumeVersion, User, utcnow
from app.pipeline import new_application
from app.services import postings
from app.services.postings import same_link

from .conftest import FakeLLM, register
from .test_discovery import _prefs
from .test_efficiency import MatchAI

JD = ("Software Engineer at Acme Robotics\nBengaluru, India\nWe are hiring a software engineer to build Python services. "
      "You will work on backend APIs, SQL and testing. 0-1 years of experience.\nSalary: INR 12,00,000 - 18,00,000 per year.\n")
LINK = "https://boards.greenhouse.io/acme/jobs/123"


@pytest.fixture
def me(client, db):
    h = register(client)
    return h, db.scalar(select(User.id))


def _store(db, uid, n=1, **kw):
    fields = {"source": "greenhouse:acme", "title": "Software Engineer", "company": f"Acme {n}", "location": "Bengaluru, India",
              "description": "Python APIs. 0-1 years.", "keyword_score": 80.0, "fetched_at": utcnow(), **kw}
    p = JobPosting(user_id=uid, dedupe_key=f"k{n}", **fields)
    db.add(p)
    db.commit()
    return p


def _import(client, h, monkeypatch, url, text=JD * 2, company="Acme"):
    monkeypatch.setattr(postings, "safe_fetch", lambda u, max_bytes=0: (u, text))
    r = client.post("/api/jobs/import", json={"url": url, "company": company}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _count(db):
    return db.scalar(select(func.count()).select_from(JobPosting))


# ------------------------------------------------------------------ importing
def test_an_imported_job_keeps_the_pay_it_states(client, me):
    h, _ = me
    pay = client.post("/api/jobs/import", json={"text": JD, "company": "Acme Robotics"}, headers=h).json()["pay"]
    assert (pay["min"], pay["max"], pay["currency"], pay["source"]) == (1_200_000, 1_800_000, "INR", "posting")


def test_stated_pay_beats_the_ais_guess_on_an_imported_job(client, me):
    """The review that follows an import also guesses pay; the job's own figure stays."""
    class Guesses(MatchAI):
        def complete_json(self, system, prompt, schema, **kw):
            if "jobs" not in schema["properties"]:  # reading the page: leave the title to the rules
                return {"title": "Software Engineer", "company": "Acme", "location": "Bengaluru", "description": JD}
            out = super().complete_json(system, prompt, schema, **kw)
            for job in out["jobs"]:
                job.update(pay_min=500_000, pay_max=700_000, pay_currency="INR", pay_period="year", pay_confidence="low")
            return out

    h, _ = me
    client.post("/api/resumes", json={"name": "base", "content": "Python SQL backend"}, headers=h)
    app.dependency_overrides[get_llm] = lambda: Guesses()
    p = client.post("/api/jobs/import", json={"text": JD}, headers=h).json()
    assert p["ai_score"] == 70 and p["pay"]["source"] == "posting" and p["pay"]["max"] == 1_800_000


def test_importing_a_link_you_already_have_finds_that_job(client, me, db, monkeypatch):
    h, uid = me
    have = _store(db, uid, url=LINK, title="Software Engineer I", company="Acme Robotics", status="dismissed")
    got = _import(client, h, monkeypatch, LINK + "?gh_src=abc&utm_source=newsletter#apply")
    assert got["id"] == have.id and got["status"] == "new" and _count(db) == 1  # back in New, not stored twice


def test_importing_the_company_page_of_an_alert_job_fills_that_job_in(client, me, db, monkeypatch):
    """An alert email names a job without describing it; its page on the company's site has the rest."""
    h, uid = me
    alert = _store(db, uid, source="alert:linkedin", url="https://www.linkedin.com/jobs/view/9", twin_url=LINK,
                   twin_source="greenhouse:acme", title="SWE, Backend", description=None, location=None, keyword_score=0.0)
    got = _import(client, h, monkeypatch, LINK)
    assert got["id"] == alert.id and _count(db) == 1
    assert "build Python services" in got["description"] and got["pay"]["min"] == 1_200_000
    assert got["title"] == "SWE, Backend"  # what it already had stays


def test_an_import_never_overwrites_what_a_stored_job_has(client, me, db, monkeypatch):
    h, uid = me
    stated = {"min": 9, "max": 9, "currency": "USD", "period": "hour", "source": "posting", "confidence": "high", "note": ""}
    _store(db, uid, url=LINK, description="The board's own text.", pay=stated)
    got = _import(client, h, monkeypatch, LINK)
    assert got["description"] == "The board's own text." and got["pay"] == stated


@pytest.mark.parametrize(("a", "b", "same"), [
    (LINK, "http://www.boards.greenhouse.io/acme/jobs/123/", True),
    (LINK + "?utm_campaign=x&source=LinkedIn", LINK, True),
    (LINK, "https://boards.greenhouse.io/acme/jobs/124", False),
    # sites that name the job in a parameter or after the #, which a looser comparison would drop
    ("https://acme.taleo.net/careersection/2/jobdetail.ftl?job=1", "https://acme.taleo.net/careersection/2/jobdetail.ftl?job=2", False),
    ("https://acme.example/careers#/jobs/1", "https://acme.example/careers#/jobs/2", False),
    ("https://acme.example/careers#apply", "https://acme.example/careers", True),
    (None, LINK, False), (None, None, False), ("", "", False),
])
def test_two_links_to_one_job(a, b, same):
    assert same_link(a, b) is same and same_link(b, a) is same


def test_two_jobs_on_one_careers_address_are_two_jobs(client, me, db, monkeypatch):
    h, _ = me
    base = "https://acme.taleo.net/careersection/2/jobdetail.ftl?job="
    first = _import(client, h, monkeypatch, base + "1", "Data Engineer\n" + JD * 2)
    second = _import(client, h, monkeypatch, base + "2", "Platform Engineer\n" + JD * 2)
    assert first["id"] != second["id"] and _count(db) == 2


# ------------------------------------------------------------------ one score
def test_a_job_has_the_same_score_wherever_it_is_shown(client, me, db):
    """The list takes points off a job outside your cities and caps one above your level. Estimating its pay, rating it
    or adding it to the pipeline showed the score without them: 80 instead of 25."""
    class PayAI(FakeLLM):
        def complete_json(self, system, prompt, schema, **kw):
            return {"pay_min": 1_000_000, "pay_max": 1_500_000, "pay_currency": "INR", "pay_period": "year",
                    "pay_confidence": "low", "pay_note": "a guess"}

    h, uid = me
    app.dependency_overrides[get_llm] = lambda: PayAI()
    _prefs(client, h, locations=["Noida", "India"], level="fresher", hide_over_level=False)
    p = _store(db, uid, location="Chennai, India", description="Python. 5+ years of experience.")
    shown = client.get("/api/jobs", headers=h).json()["items"][0]
    assert (shown["score"], shown["outside_cities"], shown["over_level"]) == (25.0, True, True)

    def same(job):
        return {k: job[k] for k in ("score", "outside_cities", "over_level")} == {
            k: shown[k] for k in ("score", "outside_cities", "over_level")}

    assert same(client.get("/api/ranking/next", headers=h).json())
    assert same(client.post(f"/api/jobs/{p.id}/pay", headers=h).json())
    assert same(client.post(f"/api/jobs/{p.id}/pay", headers=h).json())  # and when it's estimated again
    assert same(client.post(f"/api/jobs/{p.id}/label", json={"label": 1}, headers=h).json())
    assert same(client.patch(f"/api/jobs/{p.id}", json={"status": "saved"}, headers=h).json())
    assert client.post(f"/api/jobs/{p.id}/add", headers=h).json()["notes"].startswith("Match 25/100")


# ------------------------------------------------------------------ into the pipeline
def test_a_job_whose_application_you_delete_goes_back_to_new(client, me, db):
    """It stayed under In pipeline, where it could only be added again: Dismiss said it was in the pipeline already."""
    h, uid = me
    p = _store(db, uid)
    app_id = client.post(f"/api/jobs/{p.id}/add", headers=h).json()["id"]

    def listed(tab):
        return [x["id"] for x in client.get("/api/jobs", params={"status": tab}, headers=h).json()["items"]]

    assert (listed("new"), listed("added")) == ([], [p.id])
    assert client.delete(f"/api/applications/{app_id}", headers=h).status_code == 204
    assert (listed("new"), listed("added")) == ([p.id], [])
    assert client.patch(f"/api/jobs/{p.id}", json={"status": "dismissed"}, headers=h).status_code == 200


def test_a_job_with_a_very_long_title_can_be_added(client, me, db):
    """A title longer than an application holds used to fail after the row was saved, and then every list of
    applications failed with it."""
    h, uid = me
    p = _store(db, uid, title="Software Engineer " + "x" * 280, location="Bengaluru, " + "y" * 180)
    quiet = TestClient(app, raise_server_exceptions=False, headers=h)
    added = quiet.post(f"/api/jobs/{p.id}/add")
    assert added.status_code == 200, added.text
    assert added.json()["role"].startswith("Software Engineer x") and len(added.json()["role"]) == 200
    assert len(added.json()["location"]) == 120
    assert quiet.get("/api/applications").status_code == 200
    edited = quiet.patch(f"/api/applications/{added.json()['id']}", json=added.json() | {"notes": "called"})
    assert edited.status_code == 200, edited.text  # the form sends every field back


def test_new_applications_are_cut_to_their_columns():
    a = new_application(1, "created", "Added", company="C" * 300, role="R" * 300, location=None, source="s" * 99,
                        job_url="https://x.example/" + "u" * 2000, notes="n" * 5000)
    assert (len(a.company), len(a.role), len(a.source), len(a.job_url)) == (200, 200, 60, 1000)
    assert a.location is None and len(a.notes) == 5000 and a.events[0].detail == "Added"


def test_one_odd_row_never_stops_a_list(client, me, db):
    """Lists show what is stored: a row an input form would refuse is still shown."""
    h, uid = me
    db.add(Application(user_id=uid, company="Acme", role="R" * 250, events=[], rounds=[]))
    db.add(Contact(user_id=uid, name="Priya\nSharma", email="priya@mail.internal", relation="recruiter", source="email"))
    db.add(ResumeVersion(user_id=uid, name="N" * 130, content="x"))
    # on Postgres these two are refused when stored, which is as good
    if db.get_bind().dialect.name != "sqlite":
        pytest.skip("Postgres enforces the column lengths itself")
    db.commit()
    quiet = TestClient(app, raise_server_exceptions=False, headers=h)
    for path in ("/api/applications", "/api/contacts", "/api/resumes"):
        r = quiet.get(path)
        assert r.status_code == 200 and len(r.json()) == 1, f"{path}: {r.text[:200]}"


def test_what_you_type_still_has_limits(client, me):
    h, _ = me
    ok = {"company": "Acme", "role": "Engineer"}
    for field, value in {"role": "R" * 201, "company": "", "location": "L" * 121, "source": "s" * 61,
                         "job_url": "https://x.example/" + "u" * 1000}.items():
        assert client.post("/api/applications", json={**ok, field: value}, headers=h).status_code == 422, field
    made = client.post("/api/applications", json=ok, headers=h).json()
    assert client.patch(f"/api/applications/{made['id']}", json={"location": "L" * 121}, headers=h).status_code == 422
