"""How old an ad is, as it says itself. A recruiter's ads of July stood 10th, 11th and 39th on Kush's list on 31 Dec 2026, though he hides
what's over 45 days old: Google gave them a date in December, or none."""

from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import JobPosting, User, utcnow
from app.services import same
from app.services.filters import filter_reason, last_day, posted_on, posting_visible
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


def test_what_a_company_still_lists_is_open_however_old_its_text():
    """Valeo's and Hitachi's own lists have jobs that were posted a year ago."""
    raw = _ad(f"Job Posting Date: {_days_ago(330)}. Posted: {_days_ago(330)}", source="workday:acme.wd3/jobs")
    assert _fits(raw) is None and posted_on(raw) == raw.posted_at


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
