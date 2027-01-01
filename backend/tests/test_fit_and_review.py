"""The Discover review fixes: which postings fit (titles, experience, remote), what the AI reads and how its score
is capped, the list following current settings, "Review now", drop reasons, partial reads, the website served
by the API, and the Gmail return address."""

import os
import re
from datetime import datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import reset_password as R
from app import webui
from app.config import get_settings
from app.llm import get_llm
from app.models import JobPosting
from app.services import discovery as D
from app.services import fit
from app.services import sources as S
from app.services.discovery import CHECKS

from .conftest import FakeLLM, register
from .test_discovery import RECENT, TERMS, _mock, _prefs, _refresh, boards  # noqa: F401  (boards is a fixture)


# ------------------------------------------------------------------ titles, experience, remote
def test_titles_above_a_fresher_and_non_engineering_titles():
    senior = ["Machine Learning Engineer 3", "Mgr, Software Development", "ASIC Engineering Analog Design Leader",
              "Vice President, Product Engineering", "Software Engineer (L2) Supernetwork", "SDE-2", "Software Engineer II",
              "Data Engineer (2-4 yrs in AWS)", "Data Scientist_ NLP GenAI_ 3 to 5yrs", "Staff Engineer", "Dir, Engineering", "Dir-Software Engineering"]
    fine = ["Software Engineer", "Software Engineer, New Grad", "Engineer 5G Modem", "Machine Learning Intern",
            "Computer Vision Engineer - 3D Perception", "Data Scientist (0-2 years)", "SDE 1"]
    for t in senior:
        assert fit.too_senior(t, "fresher"), t
    for t in fine:
        assert not fit.too_senior(t, "fresher"), t
    assert fit.too_senior("Senior Software Engineer", "junior") and not fit.too_senior("SDE-2", "junior")
    assert not fit.too_senior("Principal Engineer", "any")

    roles = ["software engineer", "data scientist"]
    for t in ["Sales Engineer", "Regional Sales Engineer - Delhi", "Account Executive, Federal", "Financial Analyst",
              "Payroll Tax and Compliance Analyst", "Talent Acquisition Intern", "4614-Intern- Event Marketing",
              "Privacy Operations Analyst", "Analyst, Treasury Operations"]:
        assert fit.non_tech(t, roles), t
    for t in ["Software Engineer, Sales Platform", "Data Engineer, Finance", "Salesforce Developer", "Marketing Data Scientist",
              "Machine Learning Engineer, Ads", "Embedded Firmware Engineer"]:
        assert not fit.non_tech(t, roles), t
    assert not fit.non_tech("Financial Analyst", ["financial analyst"])  # a role you search for is never skipped


def test_remote_roles_must_be_open_to_india():
    open_ = ["Remote", "Remote (worldwide)", "Remote (India)", "India - Remote Based", "IN - Remote - IND, India",
             "Remote (India, United States)", "Fully Remote", "Remote - APAC", "Remote (Travel Required)"]
    closed = ["Remote - Ireland", "Remote - CA", "Remote - US", "East Coast, Remote", "Paris, France, Remote",
              "Remote-Friendly (Travel Required) | San Francisco, CA", "Remote - FL; Remote - GA; Remote - NC",
              "San Francisco (preferred) or London |REMOTE or ONSITE", "Remote - EMEA"]
    for loc in open_:
        assert fit.remote_open_to_india(loc), loc
    for loc in closed:
        assert not fit.remote_open_to_india(loc), loc


def test_ai_excerpt_keeps_the_requirements_of_long_descriptions():
    intro = "About the team. " * 150  # ~2,400 characters of company and team description
    jd = intro + "\nWhat you'll need\n\n5+ years of software engineering experience\nPython and Kubernetes\n" + "Benefits. " * 300
    ex = fit.job_excerpt(jd)
    assert len(jd) > 4000 and len(ex) <= 4100
    assert "5+ years of software engineering experience" in ex and ex.startswith("About the team.")
    assert fit.job_excerpt("short") == "short"
    no_heading = intro + "\n" + "Filler. " * 200 + "\nMust bring 4+ years of experience with C++.\n" + "More. " * 300
    assert "4+ years of experience" in fit.job_excerpt(no_heading)


def test_ai_excerpt_finds_what_a_job_asks_for_under_any_heading():
    """There was no "Requirements" in this one, so the AI judged it by the company's introduction."""
    jd = "\n".join([
        "Acme is a global technology leader. " * 20, "Job Summary:", "We hire engineers for a one-year programme.",
        "Your Responsibilities:", *[f"Take part in rotation {n} of the programme and report on it to your manager." for n in range(40)],
        "The Essentials - You Will Have:", "B.E. graduates from the 2026 batch", "Basic understanding of C and C++",
        "We are an equal opportunity employer and require no fees.", "Our benefits package includes insurance for employees with experience."])
    ex = fit.job_excerpt(jd, 1500, 300)
    lines = ex.splitlines()
    assert len(jd) > 4000 and len(ex) <= 1500 and ex.startswith("Acme is a global technology leader.")
    at = lines.index("The Essentials - You Will Have:")  # with its heading, in its place, and none of the boilerplate
    assert lines[at + 1 : at + 3] == ["B.E. graduates from the 2026 batch", "Basic understanding of C and C++"]
    assert "Your Responsibilities:" in lines[:at] and "rotation 0" in ex and "equal opportunity" not in ex and "insurance" not in ex


# ------------------------------------------------------------------ the AI review
class LenientAI(FakeLLM):
    """Rates every job 90, as an over-generous model might; records what it was shown."""

    def complete_json(self, system, prompt, schema, **kw):
        self.calls.append(prompt)
        if "jobs" in schema["properties"]:
            ids = re.findall(r"job id=(\d+)", prompt)
            return {"jobs": [{"id": i, "score": 90, "summary": "Looks great", "reasons": ["Python"], "gaps": ["Kubernetes"]} for i in ids]}
        return super().complete_json(system, prompt, schema)


def _posting(db, user_id, title, location="Noida, India", description="Python and C++", **kw):
    jp = JobPosting(user_id=user_id, source=kw.pop("source", "greenhouse:acme"), dedupe_key=f"k|{title}|{location}",
                    url=kw.pop("url", None), title=title, company=kw.pop("company", "Acme"), location=location,
                    description=description, status=kw.pop("status", "new"), keyword_score=kw.pop("keyword_score", 30.0), **kw)
    db.add(jp)
    db.commit()
    return jp


def test_review_now_sees_requirements_and_caps_jobs_above_your_level(client, db):
    from app.main import app

    llm = LenientAI()
    app.dependency_overrides[get_llm] = lambda: llm
    h = register(client)
    me = client.get("/api/auth/me", headers=h).json()["id"]
    client.post("/api/resumes", json={"name": "base", "content": "Python C++ reinforcement learning"}, headers=h)
    _prefs(client, h, locations=["Noida"], level="fresher", career_sites=[], use_adzuna=False)
    long_jd = "About BlackRock. " * 170 + "\nQualifications\n\n2+ years of software engineering experience designing systems.\n"
    mid = _posting(db, me, "AI/ML Engineer, Aladdin Data, Associate", description=long_jd + "More. " * 200)
    senior = _posting(db, me, "Backend Engineer, Payments", description="5+ years of experience building services.",
                      keyword_score=60)
    earlier = _posting(db, me, "Data Engineer, Risk", description="4+ years of experience with Spark.", ai_score=80,
                       ai_gaps=["Scala"])  # reviewed before jobs above your level were skipped
    fresher = _posting(db, me, "Software Engineer, New Grad", description="0-2 years of experience. Python.", keyword_score=25)
    r = client.post("/api/jobs/review?limit=12", headers=h)
    assert r.status_code == 202
    CHECKS.wait(me, timeout=10)
    st = client.get("/api/jobs/refresh", headers=h).json()
    assert st["state"] == "done" and st["result"] == {"kind": "review", "ai_scored": 2}
    prompt = llm.calls[-1]
    # the requirements reach the AI even when they sit deep in a long description
    assert "Stated experience: 2+ years" in prompt and "2+ years of software engineering experience" in prompt
    assert senior.title not in prompt  # 5+ years for a fresher: its score would be capped anyway, so no AI review
    jobs = {j["title"]: j for j in client.get("/api/jobs?status=all", headers=h).json()["items"]}
    assert jobs[mid.title]["ai_score"] == 90
    skipped = jobs[senior.title]
    assert skipped["ai_score"] is None and skipped["not_for_you"] == "Asks for 5+ years of experience" and skipped["score"] <= 35
    assert skipped["experience_years"] == 5
    capped = jobs[earlier.title]
    assert capped["ai_score"] == 35 and capped["ai_gaps"][0] == "Asks for 4+ years of experience"
    assert jobs[fresher.title]["ai_score"] == 90 and jobs[fresher.title]["experience_years"] == 0
    assert client.post("/api/jobs/review", headers=h).status_code == 202  # nothing left: finishes with 0
    CHECKS.wait(me, timeout=10)
    assert client.get("/api/jobs/refresh", headers=h).json()["result"]["ai_scored"] == 0


def test_new_list_follows_current_settings(client, h, db):
    me = client.get("/api/auth/me", headers=h).json()["id"]
    _prefs(client, h, locations=["Noida"], level="fresher", career_sites=[], use_adzuna=False)
    _posting(db, me, "Software Engineer")
    _posting(db, me, "Software Engineer (L2)", location="Remote - Ireland")
    _posting(db, me, "Sales Engineer")
    _posting(db, me, "Machine Learning Engineer 3")
    _posting(db, me, "Data Scientist", source="serpapi", posted_at=datetime.now() - timedelta(days=90))
    _posting(db, me, "Payroll Specialist", source="manual")  # imported by you: always shown
    _posting(db, me, "Backend Engineer", location="Bengaluru", source="alert:linkedin")  # your own alert: location not re-checked
    titles = {j["title"] for j in client.get("/api/jobs", headers=h).json()["items"]}
    assert titles == {"Software Engineer", "Payroll Specialist", "Backend Engineer"}
    _prefs(client, h, locations=["Noida"], level="any", career_sites=[], use_adzuna=False, max_age_days=120)
    titles = {j["title"] for j in client.get("/api/jobs", headers=h).json()["items"]}
    assert {"Machine Learning Engineer 3", "Data Scientist"} <= titles and "Sales Engineer" not in titles
    assert len(client.get("/api/jobs?status=all", headers=h).json()["items"]) == 7  # nothing is deleted


def test_scores_reviewed_before_the_cap_are_shown_capped(client, h, db):
    me = client.get("/api/auth/me", headers=h).json()["id"]
    _prefs(client, h, locations=["Noida"], level="fresher", career_sites=[], use_adzuna=False)
    _posting(db, me, "AI/ML Engineer, Associate", description="5+ years of software engineering experience.", ai_score=55,
             ai_gaps=["No cloud experience shown"])
    [j] = client.get("/api/jobs?status=all", headers=h).json()["items"]
    assert j["ai_score"] == 35 and j["score"] == 35 and j["ai_gaps"][0] == "Asks for 5+ years of experience"
    _prefs(client, h, locations=["Noida"], level="any", career_sites=[], use_adzuna=False)
    [j] = client.get("/api/jobs", headers=h).json()["items"]
    assert j["ai_score"] == 55 and j["ai_gaps"] == ["No cloud experience shown"]  # stored as the AI said it


# ------------------------------------------------------------------ checks: drop reasons and partial reads
def test_check_reports_why_openings_were_left_out(client, h, boards):  # noqa: F811
    _prefs(client, h, locations=["Noida"], career_sites=["greenhouse:acme"], use_adzuna=False)
    r = _refresh(client, h)
    acme = next(s for s in r["sources"] if s["token"] == "greenhouse:acme")
    assert acme["kept"] == 1 and acme["dropped"] == {"department": 1, "level": 1, "location": 1}
    src = client.get("/api/jobs/sources", headers=h).json()
    row = next(c for c in src["custom"] if c["token"] == "greenhouse:acme")
    assert row["dropped"] == acme["dropped"] and row["board"] == "acme"
    assert src["last_run"]["read"] == 1 and src["last_run"]["failed"] == 0 and src["drop_reasons"]["level"] == "above your level"


def test_microsoft_retries_once_when_rate_limited_and_keeps_partial_results(monkeypatch):
    waits = []
    monkeypatch.setattr(S.polite, "RETRY_429_DEFAULT", 6.0)
    monkeypatch.setattr(S.polite.time, "sleep", lambda s: waits.append(s))
    hits = {"n": 0}

    def handler(request):
        hits["n"] += 1
        start = int(request.url.params["start"])
        if hits["n"] == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})  # the first request: slow down, then fine
        if start == 0:
            return httpx.Response(200, json={"data": {"count": 30, "positions": [
                {"id": n, "name": f"Software Engineer {n}", "locations": ["India, Noida"], "positionUrl": f"/careers/job/{n}"}
                for n in range(1, 11)]}})
        return httpx.Response(429)  # the next page stays refused

    _mock(monkeypatch, handler)
    with pytest.raises(S.PartialResults) as e:
        S.fetch_eightfold("microsoft.com", "Microsoft", TERMS)
    assert waits == [3.0, 6.0]  # each refusal waited for once; the second named no time
    assert len(e.value.raws) == 10 and "rate-limited part-way" in str(e.value) and "kept the 10 openings" in str(e.value)

    hits["n"] = 1  # now even the first page is refused twice: nothing to keep, so it's an error
    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(lambda r: httpx.Response(429, headers={"Retry-After": "120"})))
    with pytest.raises(S.DiscoveryError, match="rate-limited"):
        S.fetch_eightfold("microsoft.com", "Microsoft", TERMS)  # a 2-minute wait isn't worth it: not retried


def test_partial_source_counts_as_read_with_a_note(client, monkeypatch):
    def partial(*a, **kw):
        raws = [S.RawPosting(source="eightfold:microsoft.com", title="Software Engineer", company="Microsoft", location="Noida, India",
                             url="https://apply.careers.microsoft.com/careers/job/1", description="Python", india_checked=True)]
        raise S.PartialResults("Microsoft careers: was rate-limited part-way, so this check kept the 1 openings listed before that.", raws)

    monkeypatch.setattr(D.S, "fetch_token", partial)
    h = register(client)
    _prefs(client, h, locations=["Noida"], career_sites=[], use_adzuna=False, companies=["microsoft"])
    r = _refresh(client, h)
    ms = next(s for s in r["sources"] if s["token"] == "eightfold:microsoft.com")
    assert ms["ok"] is True and ms["kept"] == 1 and "part-way" in ms["note"] and r["errors"] == []


def test_hn_titles_are_never_links(monkeypatch):
    def handler(request):
        if request.url.path == "/api/v1/search_by_date":
            return httpx.Response(200, json={"hits": [{"objectID": "77", "title": "Ask HN: Who is hiring? (December 2026)"}]})
        return httpx.Response(200, json={"hits": [
            {"objectID": "1", "parent_id": 77, "created_at_i": 1764547200,
             "comment_text": "Native | https://withnative.ai | AI Engineer | Remote (India)<p>Build agents"},
            {"objectID": "2", "parent_id": 77, "created_at_i": 1764547200,
             "comment_text": "Acme | Backend Engineer | San Francisco (preferred) or London |REMOTE or ONSITE<p>Go"}]})

    _mock(monkeypatch, handler)
    posts = S.fetch_hn(TERMS)
    native = next(p for p in posts if p.company == "Native")
    assert native.title == "AI Engineer" and native.india_checked
    acme = next((p for p in posts if p.company == "Acme"), None)
    assert acme is None or not fit.remote_open_to_india(acme.location or "")


# ------------------------------------------------------------------ the website, served by the API
def test_api_serves_the_website_with_page_addresses(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>")
    (dist / "assets" / "index-1.js").write_text("console.log(1)")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("not public")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)  # as with docs turned off

    @app.get("/api/health")
    def health():
        return {"ok": True}

    webui.mount(app, dist)
    c = TestClient(app)
    assert c.get("/").text == "<html>app</html>" and c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/discover").text == "<html>app</html>" and c.get("/applications/12").text == "<html>app</html>"
    assert c.get("/assets/index-1.js").text == "console.log(1)" and c.get("/favicon.svg").text == "<svg/>"
    assert c.get("/api/health").json() == {"ok": True}
    assert c.get("/api/nope").status_code == 404 and c.get("/docs").status_code == 404
    assert "not public" not in c.get("/../secret.txt").text and "not public" not in c.get("/%2e%2e/secret.txt").text


def test_website_rebuilds_only_when_its_source_changed(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.tsx").write_text("x")
    assert webui.stale(tmp_path)  # never built
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("built")
    later = (tmp_path / "src" / "main.tsx").stat().st_mtime + 10
    os.utime(tmp_path / "dist" / "index.html", (later, later))
    assert not webui.stale(tmp_path)
    os.utime(tmp_path / "src" / "main.tsx", (later + 10, later + 10))
    assert webui.stale(tmp_path)


@pytest.fixture
def frontend(tmp_path, monkeypatch):
    """A website folder and a fake npm: `npm(...)` says which steps fail; `.steps` lists the ones that ran."""
    class Npm:
        steps: list[str] = []
        fails: set[str] = set()

    npm = Npm()
    npm.steps, npm.fails = [], set()

    def run(cmd, **kw):
        npm.steps.append(cmd[1])
        return SimpleNamespace(returncode=int(cmd[1] in npm.fails))

    monkeypatch.setattr(webui.shutil, "which", lambda name: name)
    monkeypatch.setattr(webui.subprocess, "run", run)
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "package.json").write_text('{"dependencies": {"react": "19"}}')
    (tmp_path / "package-lock.json").write_text("{}")
    (tmp_path / "dist").mkdir()
    (tmp_path / "dist" / "index.html").write_text("built")
    return tmp_path, npm


def test_an_update_that_adds_a_website_package_installs_it_first(frontend):
    folder, npm = frontend
    assert webui.build(folder) and npm.steps == ["install", "run"]  # not known to be installed yet
    assert webui.build(folder) and npm.steps[2:] == ["run"]  # installed: only the build
    assert not webui.stale(folder)
    (folder / "package.json").write_text('{"dependencies": {"react": "19", "new-package": "1"}}')
    assert webui.stale(folder)
    assert webui.build(folder) and npm.steps[3:] == ["install", "run"]


def test_a_failed_install_is_tried_again_and_does_not_stop_the_build(frontend):
    folder, npm = frontend
    npm.fails = {"install"}  # offline
    assert webui.build(folder) and npm.steps == ["install", "run"]  # built with the packages already here
    assert webui.stale(folder)  # the next start tries the install again
    (folder / "node_modules").rmdir()
    assert not webui.build(folder) and npm.steps[2:] == ["install"]  # nothing to build with


def test_only_an_app_without_any_website_counts_as_failed(frontend, monkeypatch):
    folder, npm = frontend
    monkeypatch.setattr(webui, "FRONTEND", folder)
    npm.fails = {"run"}  # an old Node.js, say
    assert webui.main([]) == 0  # the last one that worked is served
    (folder / "dist" / "index.html").unlink()
    assert webui.main([]) == 1  # on a new computer there's none: Install Job Tracker.cmd stops here and says so


# ------------------------------------------------------------------ Gmail: back to where you started
def test_gmail_returns_to_the_address_the_connection_started_from(client, h, google):

    def callback_location(return_to):
        url = client.get("/api/gmail/connect", params={"return_to": return_to}, headers=h).json()["url"]
        state = parse_qs(url.split("?", 1)[1])["state"][0]
        r = client.get(f"/api/gmail/callback?error=access_denied&state={state}", follow_redirects=False)
        assert r.status_code == 302
        return r.headers["location"]

    assert callback_location("http://localhost:8000").startswith("http://localhost:8000/settings?tab=gmail&gmail=error")
    assert callback_location("http://localhost:5173").startswith("http://localhost:5173/settings?")

    fallback = get_settings().frontend_url
    assert callback_location("https://evil.example").startswith(fallback + "/settings?")  # never somewhere else
    assert callback_location("http://localhost:8000/x?y=1").startswith(fallback + "/settings?")  # an origin only
    assert RECENT  # (shared fixtures imported above)


# ------------------------------------------------------------------ forgotten email or password
def test_reset_password_from_this_computer(client, h, monkeypatch, session_factory):
    out: list[str] = []
    answers = iter(["short", "password123", "brand-new-pass-1", "brand-new-pass-1"])
    assert R.run(ask=lambda _: "1", ask_secret=lambda _: next(answers), say=out.append) == 0
    text = "\n".join(out)
    assert "kush@example.com" in text and "Done." in text
    assert "must be at least 8 characters" in text and "is too common" in text  # the rules sign-up has
    assert client.get("/api/auth/me", headers=h).status_code == 401  # signed out everywhere
    r = client.post("/api/auth/login", data={"username": "kush@example.com", "password": "brand-new-pass-1"})
    if r.status_code == 422:  # JSON login
        r = client.post("/api/auth/login", json={"email": "kush@example.com", "password": "brand-new-pass-1"})
    assert r.status_code == 200, r.text

    mismatched = iter(["first-password-1", "second-password-2"] * 3)
    assert R.run(ask=lambda _: "1", ask_secret=lambda _: next(mismatched), say=out.append) == 1
