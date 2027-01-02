"""A job that Google lists by the page of a job blog: opening it, or adding it to the pipeline, finds the company's own posting
through the link on that page, and takes its description. A check does the same by itself for a few of them, on the blogs whose
terms don't forbid it. The page is read once, and only where that's allowed."""

import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select, update

from app import blocked_sites, job_pages
from app.llm import get_llm
from app.main import app
from app.models import Application, JobPosting, User, utcnow
from app.services import closing, discovery, notify, originals
from app.services.fetching import SourceResult
from app.services.matching import about_you, resume_text_for
from app.services.sources import RawPosting, polite
from app.user_settings import Preferences, preferences_of

from .conftest import JobsAI
from .test_discovery import MatchAI, _mock, _prefs

BLOG = "https://jobsforfreshers.example/acme-off-campus-drive-2027/"
OWN = "https://careers.acme.com/en/job/ACME2016168/Software-Engineer"
STUB, WHOLE = "Acme is hiring freshers.", "Build payment APIs in Python with a small team. " * 12
LISTING = f'<h1>Acme Off Campus Drive</h1><a href="https://t.me/x">Join</a><p>Apply Link: <a href="{OWN}?utm_source=blog">Click here</a></p>'
POSTING = f'<script type="application/ld+json">{{"@type":"JobPosting","title":"Software Engineer","description":"{WHOLE}"}}</script>'


@pytest.fixture()
def stored(db, h):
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


def test_a_page_that_leads_nowhere_isnt_read_again_the_same_day(client, db, h, stored, web):
    calls = web({BLOG: "<h1>Acme Off Campus Drive</h1>"})
    p = stored()
    for _ in range(3):
        assert client.post(f"/api/jobs/{p.id}/original", headers=h).json()["can_find_own"] is False
    assert len(calls) == 1
    db.refresh(p)
    p.page_read_at -= originals.READ_AGAIN * 1.1
    db.commit()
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


# ------------------------------------------------------------------ in a check, by itself
BLOG2, BLOG3 = "https://freshers-daily.example/acme-hiring-2027/", "https://nobody-read-its-terms.example/acme/"


@pytest.fixture()
def me(client, db, h, monkeypatch):
    monkeypatch.setattr(blocked_sites, "MAY_READ", ("jobsforfreshers.example", "freshers-daily.example"))
    _prefs(client, h, career_sites=[], use_adzuna=False)
    client.post("/api/resumes", json={"name": "base", "content": "Python"}, headers=h)
    return db.scalar(select(User))


@pytest.fixture()
def check(db, me, monkeypatch):
    """Run a check in which Google finds these."""
    def run(*found, llm=None):
        monkeypatch.setattr(discovery, "fetch_all", lambda *a: [(SourceResult("serpapi", "Google", None, ok=True, fetched=len(found)), list(found))])
        result = discovery.run_discovery(db, me, llm)
        db.expire_all()
        return result
    return run


def _google(url, title="Software Engineer (Freshers)"):
    return RawPosting("serpapi", title, "Acme", "Noida", url=url, description=STUB)


def test_a_check_finds_the_companys_posting_without_your_opening_the_job(db, stored, web, check):
    calls = web({BLOG: LISTING, BLOG3: LISTING, OWN: POSTING})
    p, unknown = stored(ai_score=80, ai_summary="From the listing", ai_basis="then"), stored(BLOG3, title="Data Engineer")
    stored("https://www.shine.com/jobs/acme/1", "jsearch", title="Web Developer")  # its terms forbid it
    check()
    assert (p.twin_url, p.description) == (OWN, WHOLE.strip()) and unknown.twin_url is None
    assert (p.ai_score, p.ai_basis) == (80, None)  # its review counts until the AI has read the company's words
    check()
    assert [str(c.url) for c in calls if c.url.host != "careers.acme.com"] == [BLOG]  # each page once, and no other site's


@pytest.mark.parametrize("score", [80, 7])  # the AI looks again only from a score up, so a low one goes at once
def test_the_ai_reads_the_companys_words_in_the_same_check(db, stored, web, check, score):
    web({BLOG: LISTING, OWN: POSTING})
    p, ai = stored(ai_score=score, ai_summary="From the listing", ai_by="anthropic_api", ai_basis="then"), JobsAI()
    check(llm=ai)
    assert ("review", [p.id]) in ai.asked and p.ai_summary == "fits"


@pytest.mark.parametrize("score", [90, 7])
def test_the_ai_reads_them_too_when_the_review_came_from_another_listing(db, me, stored, web, check, score):
    web({BLOG: LISTING, OWN: POSTING})
    today = about_you(resume_text_for(db, me), preferences_of(db, me))  # so nothing but the text is a reason to read it again
    stored("https://www.shine.com/jobs/acme/1", "jsearch", ai_score=score, ai_summary="From the other", ai_by="anthropic_api", ai_basis=today)
    behind, ai = stored(), JobsAI()
    check(llm=ai)
    assert ("review", [behind.id]) in ai.asked and (behind.status, behind.ai_summary) == ("new", "fits")


def test_a_job_that_is_gone_costs_no_review_and_tells_nobody(db, me, stored, web, check):
    web({BLOG: LISTING, BLOG2: "<h1>Acme</h1>"})  # the company's page isn't there any more
    ai = JobsAI()
    result = check(_google(BLOG), _google(BLOG2, "Data Engineer (Freshers)"), llm=ai)
    gone, other = db.scalars(select(JobPosting).order_by(JobPosting.id))
    assert (gone.gone, gone.closed_at, gone.twin_url) == (1, None, OWN) and result.added == 2
    assert {i for _, ids in ai.asked for i in ids} == {other.id}
    assert [p.id for p, _ in notify.note_matches(db, me)] == [other.id]
    gone.checked_at -= timedelta(days=1)
    db.commit()
    check()
    assert gone.closed_by == "check"  # its site says so again on another day


def test_a_listing_made_from_a_template_costs_no_review_and_its_page_isnt_read(db, me, web, check):
    calls, ai = web({}), JobsAI()
    text = " ".join(f"word{i}" for i in range(120))
    check(*(RawPosting("serpapi", "Software Engineer (Freshers)", company, "Noida", url=f"{BLOG}{company}", description=f"{company}: {text}")
            for company in ("PhonePe", "Testbook", "GirnarSoft")), llm=ai)
    made = db.scalars(select(JobPosting)).all()
    assert {p.same_text for p in made} == {3} and not any(originals.can_look(p) for p in made)
    assert calls == ai.asked == [] and notify.note_matches(db, me) == []


def test_a_company_link_with_words_after_its_number_says_that_the_job_is_gone(db, me, web, check):
    """The first match that Kush's phone named on 2 Jan 2027: Qualcomm had closed it, and nobody had asked."""
    own = "https://acme.eightfold.ai/careers/job/446706882405-2026-campus-hire-associate-engineer-sw-noida-india?domain=acme.com"
    web({BLOG: LISTING.replace(f"{OWN}?utm_source=blog", own)})
    ai = JobsAI()
    check(_google(BLOG), llm=ai)
    p = db.scalar(select(JobPosting))
    assert (p.twin_source, p.twin_url, p.gone) == ("eightfold:acme.com", own, 1)
    assert ai.asked == [] and notify.note_matches(db, me) == []


def test_two_listings_that_lead_to_one_posting_are_one_new_job(db, stored, web, check):
    web({BLOG: LISTING, BLOG2: LISTING, OWN: POSTING})
    assert check(_google(BLOG), _google(BLOG2, "Acme Off Campus Drive 2027 for Software Engineer")).added == 1
    assert sorted(p.status for p in db.scalars(select(JobPosting))) == ["copy", "new"]


def test_which_pages_a_check_reads_first(db, me, stored, monkeypatch):
    sites = [f"blog{n}.example" for n in range(4)]
    monkeypatch.setattr(blocked_sites, "MAY_READ", tuple(sites))
    for n in range(16):
        stored(f"https://{sites[n % 4]}/{n}", title=f"Engineer, Team {chr(65 + n)}", keyword_score=90 - n, status="saved" if n == 13 else "new")

    def picked():
        return [int(p.url.rsplit("/", 1)[1]) for p in originals._for_a_check(db, me, Preferences(locations=["Noida"]))]

    assert picked() == [13, 0, 1, 2, 3, 4, 5, 6, 7, 8]  # one you saved, then the best matches
    for p in db.scalars(select(JobPosting).where(JobPosting.url.like("%blog0%"))):
        p.keyword_score = 95
    db.commit()
    assert [n for n in picked() if n % 4 == 0] == [0, 4, 8, 12]
    monkeypatch.setattr(originals, "PER_SITE", 2)
    assert picked() == [13, 0, 4, 1, 2, 3, 6, 7]  # no more than so many of one site
    monkeypatch.setitem(polite._bot_checked, "www.blog0.example", time.time() + 60)
    assert picked() == [13, 0, 4, 1, 2, 3, 6, 7]
    db.execute(update(JobPosting).values(url=func.replace(JobPosting.url, "https://blog", "https://www.blog")))
    db.expire_all()
    assert picked() == [13, 1, 2, 3, 6, 7]  # a site that is resting isn't asked, by the name it has in the link


def test_a_page_that_couldnt_be_read_gets_another_turn(db, me, stored):
    first, second = stored(keyword_score=90.0), stored(BLOG2, keyword_score=50.0)
    first.page_read_at = utcnow() - timedelta(days=2)
    assert originals._for_a_check(db, me, Preferences(locations=["Noida"])) == [second]
    first.page_read_at = utcnow() - timedelta(days=4)
    assert originals._for_a_check(db, me, Preferences(locations=["Noida"])) == [second, first]  # after those never read


def test_one_odd_page_doesnt_stop_a_check(db, stored, web, check, monkeypatch):
    web({BLOG: LISTING.replace(OWN, "https://[careers.acme.com/job/12345"), BLOG2: LISTING, OWN: POSTING})
    odd, fine, broken = stored(), stored(BLOG2, title="Data Engineer"), stored(BLOG2 + "x", title="Web Developer")
    read = originals._own_posting
    monkeypatch.setattr(originals, "_own_posting", lambda p: 1 / 0 if p.id == broken.id else read(p))
    ai = JobsAI()
    check(llm=ai)
    assert odd.twin_url is broken.twin_url is None and fine.twin_url == OWN
    assert odd.page_read_at and broken.page_read_at and ai.asked  # and the AI had its turn


def test_another_listing_of_the_job_can_lead_there(db, stored, web, check):
    """The one in front is on a site whose terms forbid reading it. The one that leads to the company takes its place, and its review."""
    web({BLOG: LISTING, OWN: POSTING})
    front, behind = stored("https://www.shine.com/jobs/acme/1", "jsearch", ai_score=90), stored()
    check()
    assert (front.same_as, behind.status, behind.twin_url, behind.ai_score) == (behind.id, "new", OWN, 90)


def test_the_blogs_a_check_reads_are_on_no_other_list():
    assert not any(blocked_sites.never_read(site) for site in blocked_sites.MAY_READ)
    assert set(blocked_sites.MAY_READ) <= set(job_pages.LISTINGS)
