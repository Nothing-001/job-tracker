"""Jobs stored without their description: it's read as soon as you open one, and by the checks that follow for the rest. And
a job that says next to nothing doesn't get a high score for it."""

import httpx
import pytest
from sqlalchemy import select

from app.llm import get_llm
from app.main import app
from app.models import Application, JobPosting, User, utcnow
from app.ratelimit import limiter
from app.services import fetching
from app.services.matching import ENOUGH_WORDS, awaits_review, keyword_scores
from app.user_settings import Preferences

from .test_discovery import MatchAI, _mock, _prefs, _refresh

WD, WD_API = "workday:acme.wd5/External", "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External"
WD_URL = "https://acme.wd5.myworkdayjobs.com/External/job/Noida/Software-Engineer_R1"
TEXT = "<p>Build payment APIs in Python.</p>"
PAGE = '<html><script type="application/ld+json">{"@type":"JobPosting","title":"SDE","description":"' + TEXT + '"}</script></html>'
SITES = {
    WD: (WD_URL, {"jobPostingInfo": {"jobDescription": TEXT, "location": "Noida", "country": {"descriptor": "India"}}}),
    "oracle:abc.fa.us2.oraclecloud.com/CX_1": (
        "https://abc.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/352432",
        {"items": [{"ExternalDescriptionStr": TEXT, "PrimaryLocation": "Noida, India"}]}),
    "eightfold:acme.com": ("https://acme.eightfold.ai/careers/job/563121777082903", {"data": {"jobDescription": TEXT}}),
    "smartrecruiters:acme": ("https://jobs.smartrecruiters.com/acme/7444", {"jobAd": {"sections": {"job": {"text": TEXT}}}}),
    "rippling:acme": ("https://ats.rippling.com/acme/jobs/854ee9f5-885b-4c76", {"description": {"role": TEXT, "company": ""}}),
    "radancy:careers.arm.com": ("https://careers.arm.com/job/noida/sde/33099/104468020960", PAGE),
}


@pytest.fixture()
def stored(db, h):
    """Stores a job of the signed-in account that has no description."""
    def store(source=WD, url=WD_URL, **kw):
        p = JobPosting(**{"user_id": db.scalar(select(User.id)), "source": source, "url": url, "title": "Software Engineer", "company": "Acme",
                          "location": "India", "dedupe_key": url, "status": "new", "keyword_score": 85.0, "fetched_at": utcnow(), **kw})
        db.add(p)
        db.commit()
        return p
    return store


def _site(monkeypatch, status, body):
    return _mock(monkeypatch, lambda r: httpx.Response(status, text=body) if isinstance(body, str) else httpx.Response(status, json=body))


# ------------------------------------------------------------------ when you open one
@pytest.mark.parametrize("source", SITES)
def test_opening_a_job_reads_its_description_from_its_own_site_once(client, h, stored, monkeypatch, source):
    url, answer = SITES[source]
    calls = _site(monkeypatch, 200, answer)
    p = stored(source, url)
    for _ in range(2):
        r = client.post(f"/api/jobs/{p.id}/description", headers=h)
        assert r.status_code == 200 and r.json()["description"] == "Build payment APIs in Python."
    assert len(calls) == 1
    assert client.get("/api/jobs", headers=h).json()["items"][0]["description"] == "Build payment APIs in Python."


def test_the_place_comes_with_the_description(client, h, stored, monkeypatch):
    _site(monkeypatch, 200, SITES[WD][1])
    assert client.post(f"/api/jobs/{stored().id}/description", headers=h).json()["location"] == "Noida, India"


@pytest.mark.parametrize(("source", "answer", "status", "says"), [
    ("alert:linkedin", (200, {}), 422, "Open it to read the rest."),  # nowhere to read it
    (WD, (403, {"errorCode": "S22"}), 502, "Acme's Workday site no longer has this job."),
    (WD, (500, {}), 502, "Acme's Workday site"),
    (WD, (200, {"jobPostingInfo": {"title": "x"}}), 502, "sent no description"),
])
def test_what_you_read_when_there_is_no_description_to_be_had(client, h, stored, monkeypatch, source, answer, status, says):
    _site(monkeypatch, *answer)
    p = stored(source)
    r = client.post(f"/api/jobs/{p.id}/description", headers=h)
    assert r.status_code == status and says in r.json()["detail"]


def test_a_job_the_ai_judged_by_its_title_is_judged_again_but_opening_one_never_starts_a_first_review(client, db, h, stored, monkeypatch):
    _site(monkeypatch, 200, SITES[WD][1])
    ai = MatchAI()
    app.dependency_overrides[get_llm] = lambda: ai
    client.post("/api/resumes", json={"name": "base", "content": "Python"}, headers=h)
    guessed, waiting = stored(ai_score=3, ai_summary="Only the title is known"), stored(url=WD_URL + "2")
    client.post(f"/api/jobs/{waiting.id}/description", headers=h)
    assert ai.calls == [] and waiting.ai_score is None
    client.post(f"/api/jobs/{guessed.id}/description", headers=h)
    db.refresh(guessed)
    assert (guessed.ai_score, guessed.ai_summary) == (91, "Strong overlap")


@pytest.mark.parametrize(("answer", "text"), [((200, SITES[WD][1]), "Build payment APIs in Python."), ((500, {}), None)])
def test_a_job_you_add_to_your_pipeline_brings_its_description_if_it_can(client, db, h, stored, monkeypatch, answer, text):
    _site(monkeypatch, *answer)
    assert client.post(f"/api/jobs/{stored().id}/add", headers=h).status_code == 200
    assert db.scalar(select(Application.jd_text)) == text


# ------------------------------------------------------------------ in the checks that follow
def test_a_check_reads_the_most_promising_descriptions_and_the_next_one_goes_on(client, db, h, monkeypatch):
    jobs = {f"/job/Noida/{t.replace(' ', '-')}_R{i}": t for i, t in enumerate(("Firmware Engineer", "Backend Engineer", "Software Engineer"))}
    read = []

    def site(request):
        path = request.url.path.removeprefix("/wday/cxs/acme/External")
        if path == "/jobs":
            return httpx.Response(200, json={"total": 3, "facets": [], "jobPostings": [
                {"title": t, "externalPath": p, "locationsText": "Noida, India", "postedOn": "Posted Today"} for p, t in jobs.items()]})
        read.append(jobs[path])
        return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": f"<p>{jobs[path]}: Python.</p>", "location": "Noida, India"}})

    _mock(monkeypatch, site)
    monkeypatch.setattr(fetching, "DETAILS_TOTAL", 1)
    _prefs(client, h, career_sites=[WD], use_adzuna=False)
    assert _refresh(client, h)["added"] == 3 and read == ["Software Engineer"]  # one of your roles first
    left = db.scalar(select(JobPosting).where(JobPosting.title == "Firmware Engineer"))
    assert left.description is None
    left.ai_score, left.ai_summary = 80, "Only the title is known"
    db.commit()
    limiter.reset()
    assert _refresh(client, h)["added"] == 0 and read == ["Software Engineer", "Firmware Engineer"]
    db.refresh(left)
    assert left.description == "Firmware Engineer: Python." and (left.ai_score, left.ai_summary) == (None, None)  # reviewed again, with it
    for _ in range(2):
        limiter.reset()
        _refresh(client, h)
    assert read == ["Software Engineer", "Firmware Engineer", "Backend Engineer"]  # each once, first what the AI had to guess about


# ------------------------------------------------------------------ the score of a job that says little
def _job(title, description=None, source=WD):
    return JobPosting(title=title, description=description, source=source, location="Pune", ai_score=None)


def test_a_bare_title_never_beats_a_job_that_says_what_it_wants():
    said = "Python APIs, SQL, Docker and testing. " + " ".join(f"word{i}" for i in range(ENOUGH_WORDS))
    full, bare, short = _job("Software Engineer", said), _job("Software Engineer"), _job("Software Engineer", "Python and SQL")
    keyword_scores("Python SQL Docker testing APIs software engineer", Preferences(roles=["software engineer"], locations=["Noida"]), [full, bare, short])
    assert bare.keyword_score < short.keyword_score < 30 and bare.keyword_score < full.keyword_score


def test_how_rare_a_word_is_comes_from_all_your_jobs_so_scores_from_different_checks_compare():
    prefs, others = Preferences(roles=["analyst"], locations=[]), [_job("Engineer", "Kubernetes " + " ".join(f"w{i}x{j}" for j in range(120))) for i in range(5)]
    a, b = _job("Engineer", "Kubernetes " + " ".join(f"y{j}" for j in range(120))), _job("Engineer", "Kubernetes " + " ".join(f"y{j}" for j in range(120)))
    keyword_scores("Kubernetes", prefs, [a], among=[a, *others])
    keyword_scores("Kubernetes", prefs, [*others, b])
    assert a.keyword_score == b.keyword_score


def test_the_ai_waits_for_a_description_the_app_can_still_read():
    prefs = Preferences(level="fresher")
    assert not awaits_review(_job("SDE"), prefs) and awaits_review(_job("SDE", "Python"), prefs)
    assert awaits_review(_job("SDE", source="alert:linkedin"), prefs)  # its title is all there will ever be
