"""How old an ad is, as it says itself. A recruiter's ads of July stood 10th, 11th and 39th on Kush's list on 31 Dec 2026, though he hides
what's over 45 days old: Google gave them a date in December, or none. What the company's own site still has is never too old."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import JobPosting, User, utcnow
from app.services import discovery, same
from app.services.fetching import SourceResult
from app.services.filters import company_source, filter_reason, last_day, posted_on, posting_visible
from app.services.fit import up_since
from app.services.posting_view import posting_out
from app.services.ranking import Context, features
from app.services.sources import RawPosting
from app.user_settings import Preferences

from .conftest import register
from .test_discovery import _prefs

SEEN = date(2026, 12, 30)


@pytest.mark.parametrize(("text", "day"), [
    # from real ads
    ("Moti Nagar, New Delhi, DelhiPosted: 18/07/2026Views: 13", date(2026, 7, 18)),
    ("Expressway, Noida, Uttar PradeshPosted 13/07/2026## Job Description", date(2026, 7, 13)),
    ("Bangalore north, India | Posted on 07/22/2026 GalaxEye aims to", date(2026, 7, 22)),
    ("Posted on CodeMBS: 29 Nov 2026 Canonical, the company behind Ubuntu", date(2026, 11, 29)),
    ("Posted on Universal Software's careers page on 14 December 2026. How to apply", date(2026, 12, 14)),
    ("Posted on Thales's own careers page on 13 Nov 2026; we last checked it was still open on 4 Dec 2026.", date(2026, 12, 4)),
    ("what it pays. The posting went up on 15 September 2026. The page", date(2026, 9, 15)),
    ("Engineer (EF24754 — posted Dec 22, 2026; years of experience", date(2026, 12, 22)),
    ("Stipend: ₹8–15 LPA (expected). Posted/updated: 2026-11-25. HireDoor never charges", date(2026, 11, 25)),
    ("Posted/updated: 2026-11-25. Verified open on Unstop on 24 Dec 2026.", date(2026, 12, 24)),
    ("Posting Dates: December 21, 2026 - January 4, 2027 Caterpillar is", date(2026, 12, 21)),
    # of several the latest, and so with a date that can be read in two ways
    ("Posted: 18/07/2026. Updated on 20 Dec 2026", date(2026, 12, 20)),
    ("Published 1 Aug 2026, reposted 12 Dec 2026", date(2026, 12, 12)),
    ("Posted: 05/12/2026", date(2026, 12, 5)),
    ("Posted on 12 Dec", date(2026, 12, 12)),  # the one closest to when the app saw it
])
def test_when_an_ad_says_it_was_posted(text, day):
    assert up_since(text, SEEN) == day


@pytest.mark.parametrize("text", [
    "", "Posted 3 days ago", "Posted by HR. Apply before 12 Dec 2026", "Posted by HR, apply before 12 Dec 2026", "Posted on Indeed apply before 12 Dec 2026",
    "Our privacy policy was updated on 1 June 2026.", "Results will be posted on 12 January 2027", "Internship from 1 July 2026", "Founded on 1 July 2010",
    "We published our annual report on 12 June 2026.", "Acme posted record results on 12 May 2026.", "Applications are open on 1 July 2026",
])
def test_a_date_that_says_something_else(text):
    assert up_since(text, SEEN) is None


def _ad(text, source="serpapi", posted=3, title="ML Engineer"):
    """An ad that Google says is `posted` days old."""
    return RawPosting(source, title, "Acme", "Noida, India", description=text, posted_at=utcnow() - timedelta(days=posted) if posted is not None else None)


def _days_ago(days):
    return f"{date.today() - timedelta(days=days):%d %b %Y}"


def _fits(raw, **kw):
    prefs = Preferences(locations=["Noida"], max_age_days=45, **kw)
    prefs._graduates_in = 2027
    return filter_reason(raw, prefs, company=False)


def test_an_ad_that_says_it_is_old_is_too_old_whatever_google_says():
    old, new = f"Posted: {_days_ago(160)}", f"Posted: {_days_ago(20)}"
    assert _fits(_ad(old)) == "age" == _fits(_ad(old, posted=None)) and _fits(_ad(new)) is None
    assert _fits(_ad("No date in it")) is None and _fits(_ad(new, posted=60)) == "age"  # the earlier of the two
    assert _fits(_ad(f"For the 2027 batch. {old}")) is None  # a programme for your year opens long before


def test_the_text_of_a_companys_own_posting_says_nothing_about_its_age():
    """Valeo's and Hitachi's own lists have jobs that give a date of a year ago in their text."""
    raw = _ad(f"Job Posting Date: {_days_ago(330)}. Posted: {_days_ago(330)}", source="workday:acme.wd3/jobs")
    assert posted_on(raw) == raw.posted_at


OWN, BLOG, ALERT, FORM = "https://careers.acme.com/jobs/12345", "https://freshersdunia.in/acme", "https://www.linkedin.com/jobs/view/1", "https://forms.gle/acmeCampus2027a1"


@pytest.mark.parametrize(("source", "url", "twin", "stays"), [
    ("workday:acme.wd3/jobs", "https://acme.wd3.myworkdayjobs.com/jobs/job/Noida/ML-Engineer_R1", None, True),  # the company's own list
    ("serpapi", OWN, None, True), ("jsearch", "https://jobs.lever.co/acme/1", None, True),  # found by a search, on the company's own page
    ("serpapi", BLOG, OWN, True), ("alert:linkedin", ALERT, OWN, True),  # or its page was found later, and checks follow it
    ("serpapi", BLOG, None, False), ("alert:linkedin", ALERT, None, False), ("jsearch", None, None, False),
    ("himalayas", "https://himalayas.app/companies/acme/jobs/ml", None, False),
    ("serpapi", FORM, None, False), ("serpapi", BLOG, FORM, False),  # anybody can make a form, and leave it up
])
def test_a_job_is_never_too_old_while_its_companys_site_has_it(source, url, twin, stays):
    """Kush, 1 Jan 2027: "If the listing is still there on the main website don't scrap those". Microsoft's Applied Sciences (87) would have left
    his list three days later, and 11 more of the 29 matches from companies' own lists within a month."""
    prefs = Preferences(locations=["Noida"], max_age_days=45)
    job = JobPosting(source=source, url=url, twin_url=twin, title="ML Engineer", company="Acme", location="Noida, India", posted_at=utcnow() - timedelta(days=300),
                     fetched_at=utcnow() - timedelta(days=290), seen_at=utcnow(), status="new")
    assert posting_visible(job, prefs) is stays
    job.seen_at = utcnow() - timedelta(days=12)
    assert not posting_visible(job, prefs)  # no check has found it there lately
    if twin is None:
        found = RawPosting(source, "ML Engineer", "Acme", "Noida, India", url=url, posted_at=job.posted_at)
        assert filter_reason(found, prefs, company=company_source(source)) == (None if stays else "age")


def test_a_check_keeps_an_old_opening_of_a_company_and_of_two_with_one_name_the_newer(client, db, monkeypatch):
    h = register(client)
    _prefs(client, h, career_sites=["greenhouse:acme"], locations=["Noida"], use_adzuna=False, max_age_days=45)

    def opening(title, number, days, source="greenhouse:acme", url=None):
        return RawPosting(source, title, "Acme", "Noida, India", url=url or f"https://job-boards.greenhouse.io/acme/jobs/{number}", posted_at=utcnow() - timedelta(days=days))

    listed = [opening("ML Engineer", 1, 200), opening("Data Engineer", 2, 300), opening("Data Engineer", 3, 4)]
    board = [opening("AI Engineer", 4, 200, "serpapi", BLOG)]
    monkeypatch.setattr(discovery, "fetch_all", lambda *a: [(SourceResult(raws[0].source, "Acme", None, ok=True, fetched=len(raws)), raws) for raws in (listed, board)])
    r = discovery.run_discovery(db, db.query(User).one(), None)
    assert {p["url"][-1] for p in client.get("/api/jobs", params={"min_score": 0}, headers=h).json()["items"]} == {"1", "3"}
    assert [s["dropped"] for s in r.sources] == [{}, {"age": 1}]


def test_a_stored_ad_shows_its_own_date_and_leaves_the_list():
    prefs, stored = Preferences(locations=["Noida"], max_age_days=45), {"company": "Acme", "location": "Noida, India", "seen_at": utcnow()}
    job = JobPosting(id=1, source="serpapi", title="ML Engineer", description="Posted: 18/07/2026Views: 13", status="new", keyword_score=60.0, ai_reasons=[],
                     posted_at=datetime(2026, 12, 7), fetched_at=datetime(2026, 12, 31), **stored)
    assert posting_out(job, prefs).posted_at == datetime(2026, 7, 18) and not posting_visible(job, prefs)
    job.description = "No date in it"
    job.posted_at = job.fetched_at = utcnow()
    assert posting_out(job, prefs).posted_at == job.posted_at and posting_visible(job, prefs)


def test_its_last_day_and_its_rank_go_by_that_date_too():
    old, new = (JobPosting(source="serpapi", title="ML Engineer", description=f"Posted: {day}/2026. Last date to apply: 1 August", keyword_score=60.0,
                           posted_at=datetime(2026, 12, 7), fetched_at=datetime(2026, 12, 31)) for day in ("18/07", "20/12"))
    assert last_day(old) == date(2026, 8, 1) and last_day(new) is None  # "1 August" is the one after July, and none that December means
    ctx = Context(Preferences(), None)
    ctx.now = datetime(2026, 12, 31)
    assert features(old, ctx)[5] < 0.001 < 0.3 < features(new, ctx)[5]  # how fresh it is


def test_newest_first_goes_by_the_date_an_ad_gives(client, db):
    h = register(client)
    _prefs(client, h, locations=["India"], level="fresher", min_score=0)
    for title, text, days in (("Older Engineer", f"Posted: {_days_ago(30)}", 0), ("Newer Engineer", "Python", 5)):
        db.add(JobPosting(user_id=db.scalar(select(User.id)), source="serpapi", dedupe_key=title, title=title, company=title, location="Noida, India",
                          description=text, keyword_score=50, posted_at=utcnow() - timedelta(days=days)))
    db.commit()
    page = client.get("/api/jobs", params={"sort": "newest"}, headers=h).json()
    assert [p["title"] for p in page["items"]] == ["Newer Engineer", "Older Engineer"]


def test_an_old_ad_doesnt_hide_a_new_one_for_the_same_job(db):
    """Two sites list a job, one since July. The row that stands for both is the one that your settings show."""
    user = User(email="p@x.io", name="P", password_hash="x")
    db.add(user)
    db.flush()
    text = " ".join(f"word{i}" for i in range(160))
    old, new = (JobPosting(user_id=user.id, source="serpapi", dedupe_key=site, title="ML Engineer", company="Acme", location="Noida, India", keyword_score=60.0,
                           url=f"https://{site}.example/1", description=f"{text} Posted: {_days_ago(days)}", ai_score=score, fetched_at=utcnow(), posted_at=utcnow())
                for site, days, score in (("shine", 160, 90), ("jobleads", 5, 60)))
    db.add_all([old, new])
    prefs = Preferences(locations=["Noida"], max_age_days=45)
    same.put_together(db, user, prefs)
    assert (new.status, old.status, old.same_as) == ("new", "copy", new.id) and posting_visible(new, prefs)
