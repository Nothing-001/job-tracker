"""A job that Google lists by the page of a job blog: opening it, or adding it to the pipeline, finds the company's own posting
through the link on that page, and takes its description. The page is read once, and only where that's allowed."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.llm import get_llm
from app.main import app
from app.models import Application, JobPosting, User, utcnow
from app.services import closing, originals
from app.services.fetching import SourceResult
from app.services.sources import RawPosting, polite

from .test_discovery import MatchAI, _mock

BLOG = "https://jobsforfreshers.example/acme-off-campus-drive-2027/"
OWN = "https://careers.acme.com/en/job/ACME2016168/Software-Engineer"
STUB, WHOLE = "Acme is hiring freshers.", "Build payment APIs in Python with a small team. " * 12
LISTING = f'<h1>Acme Off Campus Drive</h1><a href="https://t.me/x">Join</a><p>Apply Link: <a href="{OWN}?utm_source=blog">Click here</a></p>'
POSTING = f'<script type="application/ld+json">{{"@type":"JobPosting","title":"Software Engineer","description":"{WHOLE}"}}</script>'


@pytest.fixture()
def stored(db, h):
    originals._nothing_there.clear()

    def store(url=BLOG, source="serpapi", **kw):
        p = JobPosting(**{"user_id": db.scalar(select(User.id)), "source": source, "url": url, "title": "Software Engineer (Freshers)", "company": "Acme",
                          "location": "Noida", "description": STUB, "dedupe_key": url, "status": "new", "keyword_score": 85.0, "fetched_at": utcnow(), **kw})
        db.add(p)
        db.commit()
        return p
    return store


@pytest.fixture()
def web(monkeypatch):
    """Made-up sites: an address -> its HTML, or another address to send you on. Anything else isn't there. `out` asks programs
    to stay out."""
    monkeypatch.setattr(polite, "_resolve", lambda host: ["93.184.216.34"])

    def sites(pages, out=None):
        def answer(r):
            page = pages.get(str(r.url).split("?")[0])
            if page is None:
                return httpx.Response(404)
            if page.startswith("https://"):
                return httpx.Response(302, headers={"Location": page})
            return httpx.Response(200, text=page, headers={"Content-Type": "text/html"})
        return _mock(monkeypatch, answer, robots={out: "User-agent: *\nDisallow: /"} if out else None)
    return sites


def test_opening_a_listed_job_finds_the_companys_own_posting(client, h, stored, web):
    calls = web({BLOG: LISTING, OWN: POSTING})
    p = stored()
    row = client.get("/api/jobs", headers=h).json()["items"][0]
    assert (row["listed_on"], row["can_find_own"], row["twin_url"]) == ("jobsforfreshers.example", True, None)
    found = client.post(f"/api/jobs/{p.id}/original", headers=h).json()
    assert (found["twin_url"], found["can_find_own"], found["listed_on"]) == (OWN, False, "jobsforfreshers.example")
    assert found["description"] == WHOLE.strip()  # the company's words, instead of the listing's few
    client.post(f"/api/jobs/{p.id}/original", headers=h)
    assert [str(c.url) for c in calls] == [BLOG, OWN]  # each once


def test_the_ai_reads_the_companys_words_when_it_had_judged_the_listing(client, h, stored, web):
    app.dependency_overrides[get_llm] = lambda: MatchAI()
    client.post("/api/resumes", json={"name": "base", "content": "Python"}, headers=h)
    web({BLOG: LISTING, OWN: POSTING})
    p = stored(ai_score=91, ai_summary="From the listing")
    assert client.post(f"/api/jobs/{p.id}/original", headers=h).json()["ai_summary"] == "Strong overlap"


def test_a_link_that_only_passes_you_on_is_followed(client, h, stored, web):
    web({"https://track.example/c/1": f"{OWN}?utm_medium=email", OWN: POSTING})
    p = stored("https://track.example/c/1", "alert:email")
    assert client.post(f"/api/jobs/{p.id}/original", headers=h).json()["twin_url"] == OWN


def test_a_posting_that_cant_be_read_is_still_the_one_to_open(client, h, stored, web):
    web({BLOG: LISTING, OWN: POSTING}, out="careers.acme.com")
    found = client.post(f"/api/jobs/{stored().id}/original", headers=h).json()
    assert found["twin_url"] == OWN and found["description"] == STUB


@pytest.mark.parametrize(("pages", "out"), [
    ({BLOG: "<h1>Acme Off Campus Drive</h1><a href='https://www.acme.com/careers'>Careers</a>"}, None),  # no way to this job
    ({BLOG: LISTING, OWN: POSTING}, "jobsforfreshers.example"),  # asks programs to stay out
    ({}, None),  # the page is gone
])
def test_when_nothing_is_found_the_listing_stays_as_it_is(client, h, stored, web, pages, out):
    web(pages, out)
    found = client.post(f"/api/jobs/{stored().id}/original", headers=h)
    assert found.status_code == 200 and (found.json()["twin_url"], found.json()["description"]) == (None, STUB)


@pytest.mark.parametrize(("url", "source", "where"), [
    ("https://www.shine.com/jobs/engineer/acme/1", "jsearch", "shine.com"), ("https://in.linkedin.com/jobs/view/1", "alert:linkedin", "in.linkedin.com"),
    ("https://boards.greenhouse.io/acme/jobs/1", "serpapi", None), ("https://careers.acme.com/job/12345", "serpapi", None),
])
def test_some_pages_are_never_read_and_some_are_the_companys_already(client, h, stored, web, url, source, where):
    calls = web({})
    found = client.post(f"/api/jobs/{stored(url, source).id}/original", headers=h).json()
    assert (found["listed_on"], found["can_find_own"], found["twin_url"]) == (where, False, None) and calls == []


def test_a_page_that_leads_nowhere_isnt_read_again_the_same_day(client, h, stored, web):
    calls = web({BLOG: "<h1>Acme Off Campus Drive</h1>"})
    p = stored()
    for _ in range(3):
        assert client.post(f"/api/jobs/{p.id}/original", headers=h).json()["can_find_own"] is False
    assert len(calls) == 1
    originals._nothing_there[p.id] -= originals.READ_AGAIN * 1.1
    assert client.get("/api/jobs", headers=h).json()["items"][0]["can_find_own"] is True


def test_the_pipeline_gets_the_companys_own_page_and_words_and_keeps_the_review(client, db, h, stored, web):
    web({BLOG: LISTING, OWN: POSTING})
    client.post(f"/api/jobs/{stored(ai_score=91, ai_summary='A good fit.').id}/add", headers=h)
    added = db.scalar(select(Application))
    assert (added.job_url, added.jd_text) == (OWN, WHOLE.strip()) and added.notes.endswith("A good fit.") and "Match 9" in added.notes


# ------------------------------------------------------------------ the listing outlived the job
@pytest.mark.parametrize("answer", ["", "https://careers.acme.com/careers/errors/404.html"])  # 404, or sent to its error page
def test_a_job_that_is_gone_from_the_companys_site_says_so_at_once(client, db, h, stored, web, answer):
    """On 28 Dec 2026, 10 of the 19 postings found this way were gone, while the blog still listed them."""
    web({BLOG: LISTING, **({OWN: answer} if answer else {})})
    p = stored()
    found = client.post(f"/api/jobs/{p.id}/original", headers=h).json()
    assert (found["twin_url"], found["said_gone"], found["closed_at"], found["description"]) == (OWN, True, None, STUB)
    db.refresh(p)
    assert p.gone == 1 and p.checked_at is not None  # a second "not found", on another day, closes it


@pytest.mark.parametrize("source", ["page", "workday:acme.wd5/a_site_you_havent_ticked"])
def test_a_check_follows_it_on_a_site_that_isnt_one_of_yours(db, stored, source):
    p = stored(twin_url=OWN, twin_source=source, gone=1, checked_at=utcnow() - timedelta(days=1))
    asked = []
    closing.track(db, db.get(User, p.user_id), [], lookup=lambda *a: asked.append(a) or False, resting=lambda *a: False)
    assert asked == [(source, OWN, None)] and p.closed_by == "check"


@pytest.mark.parametrize(("theirs", "same"), [("Pune, India", False), ("Noida, Uttar Pradesh", True), ("India", True)])
def test_the_same_title_in_another_office_is_another_job(db, stored, theirs, same):
    p = stored(title="Software Engineer")
    raw = RawPosting("workday:acme.wd5/x", "Software Engineer", "Acme", theirs, url="https://acme.wd5.myworkdayjobs.com/x/job/R1")
    closing.track(db, db.get(User, p.user_id), [(SourceResult("workday:acme.wd5/x", "Acme", "acme", ok=True, fetched=1), [raw])],
                  lookup=lambda *a: None, finder=lambda *a: [])
    assert (p.twin_url is not None) is same


def test_a_check_finds_it_in_the_companys_own_list(db, stored):
    """Without asking anybody: the check has just read that list. From then on it's followed there."""
    p, linkedin = stored(), stored("https://in.linkedin.com/jobs/view/9", "jsearch", dedupe_key="b", title="Data Engineer")
    raws = [RawPosting("workday:acme.wd5/x", t, "Acme", "Noida", url=f"https://acme.wd5.myworkdayjobs.com/x/job/{t[:4]}_R1") for t in
            ("Software Engineer (Freshers)", "Data Engineer", "Payroll Manager")]
    result = SourceResult("workday:acme.wd5/x", "Acme", "acme", ok=True, fetched=3)
    report = closing.track(db, db.get(User, p.user_id), [(result, raws)], lookup=lambda *a: None, finder=lambda *a: [])
    assert report["twins"] == 2 and (p.twin_source, p.twin_url) == ("workday:acme.wd5/x", raws[0].url) and linkedin.twin_url == raws[1].url
