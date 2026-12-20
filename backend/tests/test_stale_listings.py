"""Jobs nobody can confirm, pages that say a job is closed, and a Workday data centre that keeps refusing the app."""

from datetime import timedelta

import httpx
import pytest

from app.models import JobPosting, User, utcnow
from app.services import sources as S
from app.services.filters import UNVERIFIED_HIDE_DAYS, is_unverified, posting_visible, unverified_days
from app.services.sources import BotCheck, polite
from app.services.sources.lookup import closed_by_text
from app.user_settings import Preferences

from .conftest import register


# ------------------------------------------------------------------ a data centre that keeps saying no
def test_three_companies_with_a_bot_check_pause_their_whole_workday_data_centre():
    for host in ("a.wd1.myworkdayjobs.com", "b.wd1.myworkdayjobs.com"):
        polite._bot_checked_by(host)
    polite._check_cooldown("c.wd1.myworkdayjobs.com")  # two companies: the others are still asked

    polite._bot_checked_by("c.wd1.myworkdayjobs.com")
    with pytest.raises(BotCheck):
        polite._check_cooldown("d.wd1.myworkdayjobs.com")  # three: nobody on wd1 is asked for a while
    polite._check_cooldown("d.wd5.myworkdayjobs.com")  # another data centre, and other sites, are unaffected
    polite._check_cooldown("careers.example.com")


def test_a_company_that_answers_normally_clears_the_count():
    polite._bot_checked_by("a.wd1.myworkdayjobs.com")
    polite._bot_checked_by("b.wd1.myworkdayjobs.com")
    polite._bot_check_cleared("z.wd1.myworkdayjobs.com")
    polite._bot_checked_by("c.wd1.myworkdayjobs.com")  # only one since the last good answer
    polite._check_cooldown("d.wd1.myworkdayjobs.com")


def test_a_paused_data_centre_is_asked_again_when_the_wait_is_over():
    for host in ("a", "b", "c"):
        polite._bot_checked_by(f"{host}.wd1.myworkdayjobs.com")
    polite._bot_centre_until["wd1"] = 0.001  # the wait ended
    polite._bot_checked.clear()  # and so did each company's own
    polite._check_cooldown("d.wd1.myworkdayjobs.com")
    assert "wd1" not in polite._bot_centre_until


def test_a_normal_answer_reaches_the_caller_and_resets_the_count(monkeypatch):
    polite._bot_checked_by("a.wd1.myworkdayjobs.com")
    polite._bot_checked_by("b.wd1.myworkdayjobs.com")
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    monkeypatch.setattr(S.polite, "client", lambda: httpx.Client(transport=transport))
    with polite.client() as c:
        polite._send(c, "GET", "https://z.wd1.myworkdayjobs.com/wday/cxs/z/x/jobs")
    assert "wd1" not in polite._bot_centres


# ------------------------------------------------------------------ jobs no check has confirmed lately
def _posting(user_id=1, source="workday:acme.wd5/External", age_days=0, **kw):
    seen = utcnow() - timedelta(days=age_days)
    return JobPosting(user_id=user_id, source=source, title="Software Engineer", company="Acme", location="India",
                      dedupe_key=f"k{age_days}{source}", fetched_at=seen, seen_at=seen, status="new", **kw)


def test_a_job_unconfirmed_for_ten_days_leaves_new_and_a_confirmed_one_stays():
    prefs = Preferences()
    assert unverified_days(_posting(age_days=3)) == 3
    assert posting_visible(_posting(age_days=3), prefs)
    assert not posting_visible(_posting(age_days=UNVERIFIED_HIDE_DAYS), prefs)
    assert is_unverified(_posting(age_days=UNVERIFIED_HIDE_DAYS + 5))
    assert not is_unverified(_posting(age_days=UNVERIFIED_HIDE_DAYS - 1))


def test_a_job_never_seen_counts_from_when_it_was_fetched_and_your_own_imports_always_show():
    p = _posting(age_days=20)
    p.seen_at = None
    assert unverified_days(p) == 20
    assert posting_visible(_posting(source="manual", age_days=40), Preferences())


def test_unverified_jobs_have_their_own_list(client, session_factory):
    h = register(client)
    with session_factory() as db:
        uid = db.query(User).one().id
        for age in (1, 12):
            p = _posting(user_id=uid, age_days=age)
            p.dedupe_key = f"acme|software engineer|{age}"
            p.url = f"https://x.example/{age}"
            db.add(p)
        db.commit()
    new = client.get("/api/jobs", params={"status": "new"}, headers=h).json()
    old = client.get("/api/jobs", params={"status": "unverified"}, headers=h).json()
    assert [p["unverified_days"] for p in new] == [1]
    assert [p["unverified_days"] for p in old] == [12]
    assert client.get("/api/jobs/count", headers=h).json()["new"] == 1


def test_a_new_job_expires_once_no_check_has_confirmed_it_for_a_month(client, session_factory):
    """Expiry counts from the last check that found the job, like Unverified: a job its site still lists stays,
    however long ago it was first found."""
    from app.services.discovery import _expire_stale
    from app.services.filters import EXPIRE_DAYS

    register(client)
    with session_factory() as db:
        user = db.query(User).one()
        still_listed = _posting(user_id=user.id, age_days=EXPIRE_DAYS + 15, source="greenhouse:acme")
        still_listed.seen_at = utcnow() - timedelta(days=1)  # found again yesterday
        unconfirmed = _posting(user_id=user.id, age_days=EXPIRE_DAYS + 1, source="lever:acme")
        never_seen = _posting(user_id=user.id, age_days=EXPIRE_DAYS + 1, source="adzuna")
        never_seen.seen_at = None  # counts from when it was found
        recent = _posting(user_id=user.id, age_days=EXPIRE_DAYS - 1, source="ashby:acme")
        db.add_all([still_listed, unconfirmed, never_seen, recent])
        db.commit()
        _expire_stale(db, user)
        db.commit()
        got = {p.source: p.status for p in db.query(JobPosting)}
    assert got == {"greenhouse:acme": "new", "lever:acme": "expired", "adzuna": "expired", "ashby:acme": "new"}


# ------------------------------------------------------------------ pages that say the job is closed
@pytest.mark.parametrize("html", [
    "<html><title>Careers</title><body><h1>This job is no longer accepting applications</h1></body></html>",
    "<html><title>Job not found | Acme</title><body>Sorry.</body></html>",
    "<html><body><h2>The position has been filled</h2><p>See other roles.</p></body></html>",
    "<html><body><div>Page not found</div></body></html>",
])
def test_a_page_that_says_the_job_is_closed_is_gone(html):
    assert closed_by_text(html)


def test_the_same_words_deep_in_a_description_do_not_close_a_job():
    description = "<p>" + "We build embedded software and hardware. " * 80 + "We are no longer accepting responses by post.</p>"
    html = f"<html><title>Embedded Engineer | Acme</title><body><h1>Embedded Engineer</h1>{description}</body></html>"
    assert not closed_by_text(html)


def test_a_lookup_that_reads_a_closed_page_says_gone_and_an_open_page_says_nothing_certain():
    from app.services.sources.lookup import _from_page

    gone = httpx.Response(200, text="<h1>This position is no longer available</h1>")
    assert _from_page(gone) is False
    plain = httpx.Response(200, text="<html><title>Engineer</title><body>Apply now</body></html>")
    assert _from_page(plain) is None
