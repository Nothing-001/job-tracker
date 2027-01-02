"""Closed jobs: a job is closed only when independent signals agree, never by a site's bad day."""

from datetime import timedelta

import httpx
import pytest

from app.models import JobPosting, User, utcnow
from app.services import closing
from app.services import sources as S
from app.services.fetching import SourceResult
from app.services.postings import dedupe_key, store
from app.services.sources import DiscoveryError, RawPosting, fetch_radancy, lookup_resting, polite, still_open


@pytest.fixture()
def user(db):
    u = User(email="a@b.co", name="A", password_hash="x", created_at=utcnow())
    db.add(u)
    db.commit()
    return u


def _posting(db, user, source, url, title="Firmware Engineer", company="Acme", status="new", location="Bengaluru",
             **kw):
    p = JobPosting(user_id=user.id, source=source, url=url, title=title, company=company, location=location,
                   dedupe_key=dedupe_key(company, title, location, url), status=status, **kw)
    db.add(p)
    db.commit()
    return p


def _raw(source, url, title="Firmware Engineer", company="Acme", location="Bengaluru"):
    return RawPosting(source=source, title=title, company=company, location=location, url=url)


def _listing(source, *raws, ok=True, note=None, error=None):
    return SourceResult(source, source, None, ok=ok, fetched=len(raws), error=error, note=note), list(raws)


GH = "greenhouse:acme"
GH_URL = "https://job-boards.greenhouse.io/acme/jobs/{}"
WD = "workday:acme.wd5/External"
WD_URL = "https://acme.wd5.myworkdayjobs.com/External/job/Bengaluru/Firmware-Engineer_R{}"
OTHER = _raw(GH, GH_URL.format(999), title="Other")


def _never(*_a):
    raise AssertionError("no lookup expected")


class Answers:
    """A lookup that answers from a list and remembers what it was asked."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, source, url, external_id=None):
        self.asked.append(url)
        return self.answers.pop(0) if self.answers else None


T0 = utcnow()


def _run(db, user, *listings, hours=0, lookup=_never, previous=None, finder=_never, resting=lambda _s, _u: False):
    return closing.track(db, user, list(listings), now=T0 + timedelta(hours=hours), lookup=lookup, previous=previous,
                         finder=finder, resting=resting)


def test_a_full_board_closes_a_job_only_when_its_own_page_agrees(db, user):
    p = _posting(db, user, GH, GH_URL.format(1))
    _run(db, user, _listing(GH, OTHER), hours=0)
    ask = Answers(False)
    r = _run(db, user, _listing(GH, OTHER), hours=12, lookup=ask)
    assert ask.asked == [p.url] and r["closed"] == 1 and p.closed_by == "check"
    r = _run(db, user, _listing(GH, OTHER, _raw(GH, p.url)), hours=24)
    assert r["reopened"] == 1 and p.closed_at is None and p.missed == 0  # listed again: back


def test_a_job_google_lists_by_the_company_s_own_page_is_looked_up_there(db, user):
    """Google's searches aren't a site that could be asked. Its link can be."""
    p = _posting(db, user, "serpapi", WD_URL.format(7))
    blog = _posting(db, user, "serpapi", "https://blog.example/acme-firmware-engineer", title="Firmware Engineer 2")
    ask = Answers(False, False)
    _run(db, user, lookup=ask, hours=0)
    r = _run(db, user, lookup=ask, hours=24)
    assert set(ask.asked) == {p.url} and r["closed"] == 1 and p.closed_by == "check" and blog.closed_at is None


@pytest.mark.parametrize("sites", [1, 7])
def test_jobs_on_pages_of_their_own_are_held_back_by_site(db, user, sites):
    """Half of the postings that job blogs led to were gone. Were they counted as one source, the brake would keep them all."""
    jobs = [_posting(db, user, "serpapi", f"https://careers{n % sites}.acme.com/job/{n}", title=f"Firmware Engineer, Team {chr(65 + n)}", gone=1)
            for n in range(7)]
    r = _run(db, user, lookup=lambda *_: False)
    assert (r["closed"], len(r["held"])) == ((0, 1) if sites == 1 else (7, 0))
    assert all(bool(p.closed_at) == (sites > 1) for p in jobs)


def test_a_full_board_with_unclear_lookups_closes_after_four_misses(db, user):
    p = _posting(db, user, GH, GH_URL.format(1))
    unclear = Answers()  # always None
    for h in (0, 24, 48):
        _run(db, user, _listing(GH, OTHER), hours=h, lookup=unclear)
    assert p.closed_at is None and p.missed == 3
    _run(db, user, _listing(GH, OTHER), hours=72, lookup=unclear)
    assert p.closed_at is not None


def test_a_full_listing_without_lookups_needs_three_misses(db, user):
    p = _posting(db, user, "ashby:acme", "https://jobs.ashbyhq.com/acme/1")
    other = _raw("ashby:acme", "https://jobs.ashbyhq.com/acme/9", title="Other")
    for h in (0, 12):
        _run(db, user, _listing("ashby:acme", other), hours=h)
    assert p.closed_at is None
    _run(db, user, _listing("ashby:acme", other), hours=24)
    assert p.closed_at is not None


def test_a_searched_site_needs_two_not_found_answers_on_different_days(db, user):
    p = _posting(db, user, WD, WD_URL.format(1))
    other = _raw(WD, WD_URL.format(2), title="Other")
    ask = Answers(False, True, False, False)
    _run(db, user, _listing(WD, other), hours=0, lookup=ask)  # missing once: not looked up yet
    assert ask.asked == []
    _run(db, user, _listing(WD, other), hours=12, lookup=ask)  # gone, once
    assert p.closed_at is None and p.gone == 1
    _run(db, user, _listing(WD, other), hours=36, lookup=ask)  # it's there after all: start again
    assert p.gone == 0 and p.missed == 0 and p.seen_at is not None
    _run(db, user, _listing(WD, other), hours=48, lookup=ask)  # missing once more
    _run(db, user, _listing(WD, other), hours=60, lookup=ask)  # gone, once
    assert p.closed_at is None and p.gone == 1
    _run(db, user, _listing(WD, other), hours=72, lookup=ask)  # too soon to ask again
    assert p.closed_at is None and len(ask.asked) == 3
    _run(db, user, _listing(WD, other), hours=84, lookup=ask)  # gone, a second time
    assert p.closed_at is not None and len(ask.asked) == 4


def test_a_failed_partial_or_empty_listing_never_counts_as_missing(db, user):
    p = _posting(db, user, GH, GH_URL.format(1))
    for h in range(0, 72, 12):
        _run(db, user, _listing(GH, OTHER, note="rate-limited after page 1"), hours=h)
        _run(db, user, _listing(GH, ok=False, error="timed out"), hours=h)
        _run(db, user, _listing(GH), hours=h)  # read, but listed nothing
    assert p.closed_at is None and p.missed == 0


def test_a_listing_that_shrank_by_half_shows_nothing_missing(db, user):
    p = _posting(db, user, GH, GH_URL.format(1))
    small = [_raw(GH, GH_URL.format(100 + i), title=f"Job {i}") for i in range(5)]
    r = _run(db, user, _listing(GH, *small), previous={GH: 40})
    assert r["suspect"] == [GH] and p.missed == 0
    r = _run(db, user, _listing(GH, *small), hours=12, previous={GH: 8})  # a small board: no brake
    assert r["suspect"] == [] and p.missed == 1 and r["counts"] == {GH: 5}


def test_another_opening_with_its_name_doesnt_keep_a_job_up(db, user):
    """Of 261 jobs on 15 companies' lists, 12 stood there only because the company had another with that title and place, and five of the six
    that were asked about were gone (1 Jan 2027)."""
    p, without_link = _posting(db, user, GH, GH_URL.format(1)), _posting(db, user, GH, None, title="Data Engineer")
    listed = _raw(GH, GH_URL.format(2)), _raw(GH, None, title="Data Engineer")
    _run(db, user, _listing(GH, *listed))
    _run(db, user, _listing(GH, *listed), hours=12, lookup=Answers(False))
    assert p.closed_at is not None and without_link.closed_at is None and without_link.missed == 0


def test_a_check_that_would_close_most_of_a_sources_jobs_closes_none(db, user):
    jobs = [_posting(db, user, GH, GH_URL.format(i), title=f"Job {i}", missed=3) for i in range(10)]
    r = _run(db, user, _listing(GH, OTHER))  # all 10 at their fourth miss
    assert r["held"] == [GH] and r["closed"] == 0 and all(j.closed_at is None for j in jobs)
    keep = [_raw(GH, j.url, title=j.title) for j in jobs[3:]]
    r = _run(db, user, _listing(GH, OTHER, *keep), hours=12)  # 3 of 10 still gone: fine
    assert r["closed"] == 3 and r["held"] == []


def test_lookups_are_capped_per_site_and_a_pending_second_answer_goes_first(db, user):
    jobs = [_posting(db, user, WD, WD_URL.format(f"{i}x"), title=f"Engineer, Team {chr(65 + i)}", missed=5) for i in range(10)]
    jobs[9].gone, jobs[9].checked_at = 1, T0 - timedelta(days=1)
    ask = Answers()
    _run(db, user, _listing(WD, _raw(WD, WD_URL.format("zz"), title="Other")), lookup=ask)
    assert len(ask.asked) == closing.PER_SITE and ask.asked[0] == jobs[9].url  # one Workday data centre


def test_a_site_refusing_the_app_gives_its_lookups_to_sites_that_can_answer(db, user):
    """Himalayas is in its bot-check wait: its jobs aren't looked up (they'd be refused unasked) and stay due, and
    the Workday jobs get their lookups."""
    wd = [_posting(db, user, WD, WD_URL.format(f"{i}w"), title=f"Engineer, Team {chr(65 + i)}", missed=5) for i in range(4)]
    him = [_posting(db, user, "himalayas", f"https://himalayas.app/companies/acme/jobs/job-{i}", title=f"Remote engineer, Team {chr(65 + i)}")
           for i in range(4)]
    ask = Answers()
    r = _run(db, user, _listing(WD, _raw(WD, WD_URL.format("zz"), title="Other")), lookup=ask,
             resting=lambda source, url: source == "himalayas")
    assert sorted(ask.asked) == sorted(p.url for p in wd) and r["waiting"] == 4 and r["looked_up"] == 4
    assert all(p.checked_at is None for p in him)  # still due: looked up once Himalayas takes requests again


def test_a_lookup_knows_the_site_it_asks(monkeypatch):
    asked = []
    monkeypatch.setattr(polite, "resting", lambda host: asked.append(host) or host == "boards-api.greenhouse.io")
    monkeypatch.setattr("app.services.sources.lookup.resting", polite.resting)
    assert lookup_resting(GH, GH_URL.format(1)) is True  # Greenhouse jobs are looked up on its API host
    assert lookup_resting(WD, WD_URL.format(1)) is False
    assert lookup_resting("himalayas", "https://himalayas.app/companies/acme/jobs/x") is False
    assert lookup_resting("lever:acme", "https://jobs.eu.lever.co/acme/0b0e5f7c-1111-2222-3333-444455556666") is False
    assert asked == ["boards-api.greenhouse.io", "acme.wd5.myworkdayjobs.com", "himalayas.app", "api.eu.lever.co"]
    assert lookup_resting("adzuna", "https://www.adzuna.in/x") is False and len(asked) == 4  # no lookup at all


def test_a_bot_checked_site_is_resting_until_its_wait_ends():
    polite.reset_politeness()
    assert not lookup_resting("himalayas", "https://himalayas.app/companies/acme/jobs/x")
    polite._bot_checked_by("himalayas.app")
    assert lookup_resting("himalayas", "https://himalayas.app/companies/acme/jobs/x")
    assert not lookup_resting(GH, GH_URL.format(1))
    polite.reset_politeness()


def test_you_can_mark_a_job_closed_or_still_open(db, user):
    p = _posting(db, user, GH, GH_URL.format(1), missed=1)
    closing.set_closed(p, True)
    db.commit()
    _run(db, user, _listing(GH, _raw(GH, p.url)))
    assert p.closed_by == "you" and p.closed_at  # a check only reopens what a check closed
    closing.set_closed(p, False)
    db.commit()
    for h in range(12, 120, 12):
        _run(db, user, _listing(GH, OTHER), hours=h, lookup=lambda *a: False)
    assert p.closed_at is None and p.closed_by == "open"  # you said it's open: checks don't close it


def test_a_linkedin_job_follows_the_same_job_on_the_company_site(db, user):
    li = _posting(db, user, "alert:linkedin", "https://www.linkedin.com/comm/jobs/view/123/",
                  title="2027 Campus Hire_Associate Engineer_SW", company="Qualcomm")
    src = "eightfold:qualcomm.com"
    twin = _raw(src, "https://careers.qualcomm.com/careers/job/446700000001",
                title="2027 Campus Hire - Associate Engineer - SW", company="Qualcomm")
    lookalike = _raw(src, "https://careers.qualcomm.com/careers/job/446700000002",
                     title="2027 Campus Hire - Associate Engineer - HW", company="Qualcomm")
    r = _run(db, user, _listing(src, twin, lookalike))
    assert r["twins"] == 1 and li.twin_url == twin.url and li.twin_source == src and li.seen_at is not None
    ask = Answers(False, False)
    for h in (12, 24, 48):  # the company took it down: missing twice, then "not found" on two days
        _run(db, user, _listing(src, lookalike), hours=h, lookup=ask)
    assert li.closed_at is not None and ask.asked == [twin.url, twin.url]


def test_no_twin_when_ambiguous_or_from_another_company(db, user):
    li = _posting(db, user, "alert:linkedin", "https://www.linkedin.com/comm/jobs/view/5/", title="Software Engineer",
                  location=None)
    two = [_raw(GH, GH_URL.format(i), title="Software Engineer", location=loc) for i, loc in ((1, "Pune"), (2, "Noida"))]
    elsewhere = _raw("greenhouse:other", "https://job-boards.greenhouse.io/other/jobs/1", title="Software Engineer",
                     company="Other")
    _run(db, user, _listing(GH, *two), _listing("greenhouse:other", elsewhere))
    assert li.twin_url is None
    li.location = "Noida, Uttar Pradesh, India"
    _run(db, user, _listing(GH, *two), hours=12)
    assert li.twin_url == two[1].url  # the same city settles it


def test_a_job_you_imported_by_link_is_looked_up_now_and_then(db, user):
    ats = _posting(db, user, "manual", GH_URL.format(77))
    page = _posting(db, user, "manual", "https://careers.example.com/jobs/77", title="Elsewhere")
    li = _posting(db, user, "manual", "https://www.linkedin.com/jobs/view/77/", title="On LinkedIn")
    asked = []

    def lookup(source, url, external_id=None):
        asked.append((source, url))
        return False if url == ats.url else None

    for h in (0, 12, 24):
        _run(db, user, hours=h, lookup=lookup)  # no listings at all: each looked up at most once a day
    assert asked == [("greenhouse:acme", ats.url), ("page", page.url)] * 2  # LinkedIn is never fetched
    assert ats.closed_at is not None and page.closed_at is None and li.closed_at is None


def test_himalayas_jobs_are_looked_up_on_a_timer_whatever_its_search_shows(db, user):
    p = _posting(db, user, "himalayas", "https://himalayas.app/companies/acme/jobs/ml-engineer?utm_source=api")
    other = _raw("himalayas", "https://himalayas.app/companies/acme/jobs/other", title="Other")
    ask = Answers(False, False)
    _run(db, user, _listing("himalayas", other), lookup=ask)  # looked up straight away: its search moves daily
    assert ask.asked == [p.url] and p.gone == 1 and p.closed_at is None
    _run(db, user, hours=24, lookup=ask)  # Himalayas wasn't read this time: looked up all the same
    assert p.closed_at is not None


def test_an_imported_link_on_a_board_you_follow_closes_like_the_boards_own_jobs(db, user):
    p = _posting(db, user, "manual", GH_URL.format(78))
    ask = Answers(False)
    for h in (0, 24):
        _run(db, user, _listing(GH, OTHER), hours=h, lookup=ask)  # missing twice, then "not found" once
    assert p.closed_at is not None and ask.asked == [p.url]


def test_a_site_that_keeps_failing_still_gets_its_jobs_looked_up(db, user):
    p = _posting(db, user, WD, WD_URL.format(1))
    gone_twice = Answers(False, False)
    failed = _listing(WD, ok=False, error="rate-limited")
    _run(db, user, failed, hours=24, lookup=gone_twice)  # unseen for a day: nothing yet
    assert gone_twice.asked == [] and p.missed == 0
    _run(db, user, failed, hours=80, lookup=gone_twice)  # unseen for over three days: looked up on its own
    assert gone_twice.asked == [p.url] and p.gone == 1 and p.closed_at is None
    _run(db, user, failed, hours=104, lookup=gone_twice)  # a second "not found" on another day closes it
    assert p.closed_at is not None


def test_jobs_from_a_source_you_dropped_are_left_alone(db, user):
    _posting(db, user, WD, WD_URL.format(1))
    _run(db, user, _listing("greenhouse:other", _raw("greenhouse:other", GH_URL.format(5))), hours=200)  # _never


def test_a_job_a_check_closed_is_looked_up_once_more_two_days_later(db, user):
    p = _posting(db, user, GH, GH_URL.format(1), missed=1)
    q = _posting(db, user, GH, GH_URL.format(2), title="Data Engineer", missed=1)
    _run(db, user, _listing(GH, OTHER), lookup=Answers(False, False))  # both missing twice and not found: closed
    assert p.closed_at is not None and q.closed_at is not None
    _run(db, user, _listing(GH, OTHER), hours=24)  # too soon to look again (_never)
    asked = Answers(True, False)
    r = _run(db, user, _listing(GH, OTHER), hours=50, lookup=asked)  # two days on: p's page is back, q's isn't
    assert asked.asked == [p.url, q.url] and r["reopened"] == 1 and p.closed_at is None and q.closed_at is not None
    assert r["answers"] == {"greenhouse": {"open": 1, "gone": 1}}
    _run(db, user, _listing(GH, OTHER), hours=100)  # q was confirmed gone: not asked again (_never)
    assert q.closed_at is not None


def test_a_full_listing_without_lookups_closes_only_on_a_fresh_listing(db, user):
    p = _posting(db, user, "ashby:acme", "https://jobs.ashbyhq.com/acme/1", missed=2)
    _run(db, user, _listing("ashby:acme", ok=False, error="timed out"))
    assert p.closed_at is None  # three misses need three listings that actually came back


def test_the_report_keeps_a_failed_sources_last_count_and_counts_answers(db, user):
    _posting(db, user, WD, WD_URL.format(1), missed=5)
    r = _run(db, user, _listing(WD, _raw(WD, WD_URL.format(2), title="Other")), _listing(GH, ok=False, error="x"),
             lookup=Answers(None), previous={GH: 40, "lever:gone": 9})
    assert r["counts"] == {WD: 1, GH: 40} and r["answers"] == {"workday": {"unclear": 1}}


def test_an_alert_job_is_searched_for_on_its_companys_site(db, user):
    li = _posting(db, user, "alert:linkedin", "https://www.linkedin.com/comm/jobs/view/9/",
                  title="Associate Engineer - RF SW", company="Qualcomm")
    src = "eightfold:qualcomm.com"
    other = _raw(src, "https://careers.qualcomm.com/careers/job/1", title="Staff Engineer", company="Qualcomm")
    hit = _raw(src, "https://careers.qualcomm.com/careers/job/2", title="Associate Engineer, RF SW", company="Qualcomm")
    asked = []

    def finder(source, company, title):
        asked.append((source, company, title))
        return [other, hit]

    r = _run(db, user, _listing(src, other), finder=finder)  # the usual listing doesn't have it; a title search does
    assert asked == [(src, "Qualcomm", li.title)] and r["twins"] == 1 and li.twin_url == hit.url
    assert li.seen_at is not None and li.missed == 0  # the search just found it: that counts as seen


def test_a_long_site_name_is_stored_whole(db, user):
    source = "workday:rockwellautomation.wd1/External-Rockwell-Automation-Early-Careers"
    raw = _raw(source, "https://rockwellautomation.wd1.myworkdayjobs.com/External-Rockwell-Automation-Early-Careers/job/Noida/X_R2",
               title="Engineer In Training", company="Rockwell Automation")
    stored = store(db, user, raw, "a key")
    li = _posting(db, user, "alert:linkedin", "https://www.linkedin.com/comm/jobs/view/6/", title=raw.title, company=raw.company)
    _run(db, user, _listing(source, raw))
    db.commit()
    db.expire_all()
    assert stored.source == source and li.twin_source == source


def test_title_searches_are_spaced_out_and_need_a_site_that_answered(db, user):
    li = _posting(db, user, "alert:linkedin", "https://www.linkedin.com/comm/jobs/view/8/",
                  title="RF Systems Engineer", company="Qualcomm")
    src = "eightfold:qualcomm.com"
    other = _raw(src, "https://careers.qualcomm.com/careers/job/1", title="Staff Engineer", company="Qualcomm")
    searches = []

    def nothing(source, company, title):
        searches.append(title)
        raise S.DiscoveryError("timed out")

    _run(db, user, _listing(src, ok=False, error="timed out"), finder=_never)  # its site didn't answer: no search
    _run(db, user, _listing(src, other), hours=1, finder=nothing)
    _run(db, user, _listing(src, other), hours=30)  # searched a day ago: not again yet (_never)
    _run(db, user, _listing(src, other), hours=80, finder=nothing)
    assert searches == [li.title, li.title] and li.twin_url is None


def test_still_open_now_asks_the_jobs_own_site(db, user):
    gh = _posting(db, user, GH, GH_URL.format(1), missed=3, gone=1)
    closing._close(gh, T0)
    assert closing.check_now(gh, lookup=lambda *a: True) == ("open", "Acme's Greenhouse board")
    assert gh.closed_at is None and gh.missed == 0 and gh.gone == 0  # open after all: reopened
    wd = _posting(db, user, WD, WD_URL.format(2), title="Data Engineer")
    assert closing.check_now(wd, lookup=lambda *a: False) == ("gone", "Acme's Workday site")
    assert wd.closed_at is None and wd.gone == 0  # one answer only reports: closing takes answers on two days
    li = _posting(db, user, "alert:linkedin", "https://www.linkedin.com/comm/jobs/view/7/", title="SDE")
    assert closing.check_now(li, lookup=_never) == ("unsupported", None)


def test_still_open_api(client, h, session_factory, monkeypatch):
    with session_factory() as db:
        u = db.query(User).one()
        pid = _posting(db, u, GH, GH_URL.format(1)).id
    monkeypatch.setattr("app.services.closing.still_open", lambda *a: None)
    r = client.post(f"/api/jobs/{pid}/still-open", headers=h)
    assert r.status_code == 200 and r.json()["answer"] == "unclear" and r.json()["posting"]["id"] == pid
    assert client.post("/api/jobs/999999/still-open", headers=h).status_code == 404


def test_the_api_keeps_closed_jobs_out_of_new_and_lists_them_under_closed(client, h, session_factory):
    with session_factory() as db:
        u = db.query(User).one()
        ids = (_posting(db, u, GH, GH_URL.format(1)).id, _posting(db, u, GH, GH_URL.format(2), title="Data Engineer").id)
    r = client.put(f"/api/jobs/{ids[0]}/closed", json={"closed": True}, headers=h)
    assert r.status_code == 200 and r.json()["closed_by"] == "you" and r.json()["status"] == "new"
    assert [p["id"] for p in client.get("/api/jobs?status=new", headers=h).json()["items"]] == [ids[1]]
    assert [p["id"] for p in client.get("/api/jobs?status=closed", headers=h).json()["items"]] == [ids[0]]
    assert client.get("/api/jobs", headers=h).json()["total"] == 1
    client.put(f"/api/jobs/{ids[0]}/closed", json={"closed": False}, headers=h)
    assert len(client.get("/api/jobs?status=new", headers=h).json()["items"]) == 2


# ------------------------------------------------------------------ the lookups themselves
def _site(status, body=None, text=None, headers=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if text is not None:
            return httpx.Response(status, text=text, headers=headers)
        return httpx.Response(status, json=body if body is not None else {}, headers=headers)
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


def _eightfold(newer, older):
    """A site whose two APIs answer differently: a status and a body each."""
    def handler(request: httpx.Request) -> httpx.Response:
        status, body = newer if "/pcsx/" in request.url.path else older
        return httpx.Response(status, text=body) if isinstance(body, str) else httpx.Response(status, json=body)
    return lambda: httpx.Client(transport=httpx.MockTransport(handler))


EF, EF_URL = "eightfold:acme.com", "https://acme.eightfold.ai/careers/job/563121777082903"
NOT_THERE = {"status": 404, "error": {"message": "Position not found"}, "data": {}}
OLD_RECORD = (200, {"id": 563121777082903, "name": "Engineer"})  # the older API has it even for a job that was taken down
TAKEN_DOWN = {"errorCode": "S22", "httpStatus": 403, "message": "permission denied"}  # Workday's answer about such a job
PAGE = ('<html><script type="application/ld+json">{{"@type":"JobPosting","title":"SoC Engineer",'
        '"validThrough":"{}"}}</script></html>')
ORACLE_URL = "https://abc.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/352432"
ARM = "https://careers.arm.com/job/bengaluru/soc-engineer/33099/104468020960"
HIM = "https://himalayas.app/companies/acme/jobs/ml-engineer?utm_source=api"


@pytest.mark.parametrize(("source", "url", "reply", "expect"), [
    (GH, GH_URL.format(5462972008), _site(404), False),
    (GH, GH_URL.format(5462972008), _site(200, {"id": 5462972008}), True),
    (GH, "https://acme.com/careers?gh_jid=123", _site(404), False),
    ("lever:acme", "https://jobs.lever.co/acme/0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0", _site(404), False),
    ("radancy:careers.arm.com", ARM, _site(404, text="gone"), False),
    ("radancy:careers.arm.com", ARM, _site(200, text=PAGE.format("2026-01-01")), False),  # applications closed
    ("radancy:careers.arm.com", ARM, _site(200, text=PAGE.format("2099-01-01")), True),
    ("radancy:careers.arm.com", ARM, _site(200, text="<html>search page</html>"), None),
    (WD, WD_URL.format(1), _site(404, {"errorCode": "HTTP_404"}), False),
    (WD, WD_URL.format(1), _site(200, {"jobPostingInfo": {"title": "x"}}), True),
    (WD, WD_URL.format(1), _site(200, {"something": "else"}), None),
    (WD, WD_URL.format(1), _site(500), None),
    (WD, WD_URL.format(1), _site(403, TAKEN_DOWN), False),
    (WD, WD_URL.format(1), _site(403, {"errorCode": "S99"}), None),  # any other refusal says nothing about the job
    (WD, WD_URL.format(1), _site(403, text="Forbidden"), None),
    (WD, "https://elsewhere.example/job/1", _site(404), None),  # not a link on that site: not looked up
    (WD, "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Pune/X_R9", _site(404), False),  # copied from a browser
    ("workday:rockwellautomation.wd1/External-Rockwell-Automation-Early-Careers",
     "https://rockwellautomation.wd1.myworkdayjobs.com/External-Rockwell-Automation-Early-Careers/job/Noida/E_R1",
     _site(200, {"jobPostingInfo": {"title": "Engineer"}}), True),
    ("oracle:abc.fa.us2.oraclecloud.com/CX_1", ORACLE_URL, _site(200, {"items": []}), False),
    ("oracle:abc.fa.us2.oraclecloud.com/CX_1", ORACLE_URL, _site(200, {"items": [{"Id": 1}]}), True),
    ("smartrecruiters:acme", "https://jobs.smartrecruiters.com/acme/7444", _site(404), False),
    ("smartrecruiters:acme", "https://jobs.smartrecruiters.com/acme/7444", _site(200, {"active": True}), True),
    ("smartrecruiters:acme", "https://jobs.smartrecruiters.com/acme/7444", _site(200, {"active": False}), False),
    ("smartrecruiters:acme", "https://jobs.smartrecruiters.com/acme/7444", _site(200), None),
    (EF, EF_URL, _site(404), False),
    (EF, EF_URL, _eightfold((200, {"data": {"id": 1}}), (404, {})), True),
    (EF, EF_URL, _eightfold((404, NOT_THERE), OLD_RECORD), False),
    (EF, EF_URL, _eightfold((403, "PCSX is not enabled"), OLD_RECORD), None),  # a record doesn't make it open
    (EF, EF_URL, _eightfold((403, "PCSX is not enabled"), (404, {})), False),
    (EF, EF_URL, _eightfold((404, "<html>"), OLD_RECORD), None),  # not the newer API's own answer
    ("ashby:acme", "https://jobs.ashbyhq.com/acme/1", _site(404), None),  # no lookup for Ashby
    ("himalayas", HIM, _site(302, text="", headers={"location": "/jobs?from=missing-job"}), False),
    ("himalayas", HIM, _site(302, text="", headers={"location": "/companies/acme/jobs/ml-engineer"}), None),
    ("himalayas", HIM, _site(200, text=PAGE.format("2099-01-01")), True),
    ("himalayas", "https://himalayas.app/jobs?q=engineer", _site(404), None),  # not a job's page
    ("page", "https://careers.example.com/jobs/77", _site(404, text="gone"), False),
    ("page", "https://careers.example.com/jobs/77", _site(200, text=PAGE.format("2099-01-01")), True),
    ("page", "https://careers.example.com/jobs/77", _site(200, text="<html>Apply</html>"), None),
    ("page", "https://www.linkedin.com/jobs/view/77/", _site(404), None),  # never fetched
])
def test_lookups_answer_only_on_a_clear_reply(monkeypatch, source, url, reply, expect):
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])
    monkeypatch.setattr("app.services.sources.lookup.client", reply)
    assert still_open(source, url) is expect


UUID = "0b1c2d3e-4f50-6172-8394-a5b6c7d8e9f0"
SR_URL = "https://jobs.smartrecruiters.com/acme/"


@pytest.mark.parametrize(("source", "theirs", "found"), [  # as the company's own list has it, and as a blog or Google does
    (EF, EF_URL, f"{EF_URL}-2026-campus-hire-associate-engineer-sw-india?domain=acme.com"),
    ("smartrecruiters:acme", SR_URL + "103415610", SR_URL + "103415610-immediate-hiring-software-engineer-php-fresher"),
    (GH, GH_URL.format(7270660), "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=7270660"),
    (GH, GH_URL.format(7270660), "https://boards.greenhouse.io/embed/job_app?token=7270660&for=acme"),
    (WD, WD_URL.format(1), WD_URL.format(1).replace("/External/", "/en-GB/External/") + "/"),
])
def test_a_link_in_another_form_asks_about_the_same_job(monkeypatch, source, theirs, found):
    asked: dict[str, list[str]] = {}
    for url in (theirs, found):
        calls = asked[url] = []
        monkeypatch.setattr("app.services.sources.lookup.client", lambda calls=calls: httpx.Client(transport=httpx.MockTransport(
            lambda r: calls.append(str(r.url)) or httpx.Response(404))))
        assert still_open(source, url) is False
    assert asked[theirs] == asked[found] != []


@pytest.mark.parametrize("last", ["7444", UUID, "12345678-4f50-6172-8394-a5b6c7d8e9f0", "REF1234-5"])
def test_only_words_after_a_number_are_left_out(last):
    assert S.lookup.smartrecruiters_posting("acme", SR_URL + last, None).endswith(f"/postings/{last}")


@pytest.mark.parametrize(("source", "theirs", "found"), [
    ("workable:acme", ("1630D704D0", "https://apply.workable.com/j/1630D704D0"), "https://apply.workable.com/acme/j/1630D704D0/"),
    ("rippling:acme", (UUID, f"https://ats.rippling.com/acme/jobs/{UUID}"), f"https://ats.rippling.com/en-GB/acme/jobs/{UUID}"),
    ("breezy:acme", ("4c20e7e1f3a5", "https://acme.breezy.hr/p/4c20e7e1f3a5-engineer"), "https://acme.breezy.hr/p/4c20e7e1f3a5-firmware-engineer"),  # its old title
    (GH, ("7270660", "https://www.acme.com/open-positions/?gh_jid=7270660"), "https://job-boards.greenhouse.io/embed/job_app?for=acme&token=7270660"),
    ("lever:acme", (10020, "https://jobs.lever.co/acme/engineer?id=10020"), "https://jobs.lever.co/acme/10020"),  # a reader gives the id as its site does
])
def test_a_link_in_another_form_is_on_the_list_by_its_number(db, user, source, theirs, found):
    """Until 2 Jan 2027 such a job counted as missing. Tower Research's was closed that way, and nobody had been asked."""
    number, url = theirs
    listed = [RawPosting(source=source, title="Engineer", company="Acme", url=url, external_id=number), _raw(source, "https://acme.com/9", title="Other")]
    here, gone = (_posting(db, user, "serpapi", f"https://blog.example/{n}", title=f"Engineer {n}", twin_source=source, twin_url=link)
                  for n, link in enumerate((found, found.replace("0", "8"))))
    for day in range(4):
        _run(db, user, _listing(source, *listed), hours=24 * day, lookup=Answers())
    assert (here.missed, here.closed_at) == (0, None) and here.seen_at == T0 + timedelta(days=3) and gone.closed_by == "check"


def test_one_number_for_a_job_in_two_places_says_nothing_about_either(db, user):
    """Workday has a link for each place, with "-1" or "-2" behind the number. Only the one that's listed is open."""
    p = _posting(db, user, WD, WD_URL.format("10020-1"), external_id="R10020")
    there = RawPosting(source=WD, title="Firmware Engineer", company="Acme", location="Pune", url=WD_URL.format("10020-2"), external_id="R10020")
    _run(db, user, _listing(WD, there))
    assert p.missed == 1


@pytest.mark.parametrize(("source", "url", "gone"), [(WD, WD_URL.format(1), _site(403, TAKEN_DOWN)),
                                                      (EF, EF_URL, _eightfold((404, NOT_THERE), OLD_RECORD))])
def test_a_job_its_site_took_down_closes_on_the_second_day(db, user, monkeypatch, source, url, gone):
    """The whole way, in the sites' own words: missing from the searches, then "gone" when asked, on two days."""
    monkeypatch.setattr("app.services.sources.lookup.client", gone)
    p = _posting(db, user, source, url)
    other = _listing(source, _raw(source, url[:-1] + "7", title="Other"))
    closed = [_run(db, user, other, hours=hours, lookup=still_open)["closed"] for hours in (0, 12, 24, 36)]
    assert closed == [0, 0, 0, 1] and p.closed_by == "check"


def test_an_imported_page_on_a_private_address_is_never_fetched(monkeypatch):
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["10.0.0.7"])
    monkeypatch.setattr("app.services.sources.lookup.client", _never)
    assert still_open("page", "https://intranet.example.com/jobs/1") is None


# ------------------------------------------------------------------ Radancy (careers.arm.com, careers.synopsys.com)
INDEX = """<sitemapindex><sitemap><loc>https://careers.arm.com/sitemap1.xml</loc></sitemap>
<sitemap><loc>https://elsewhere.example/sitemap.xml</loc></sitemap></sitemapindex>"""
URLSET = """<urlset><url><loc>https://careers.arm.com</loc></url>
<url><loc>https://careers.arm.com/job/bengaluru/senior-r-and-d-engineer-5g/33099/104468020960</loc></url>
<url><loc>https://careers.arm.com/job/cambridge/staff-engineer/33099/104468020961</loc></url>
<url><loc>https://careers.arm.com/category/software-engineering-jobs/33099/8081696/1</loc></url></urlset>"""
JOB = """<script type="application/ld+json">{"@context":"http://schema.org","@type":"JobPosting",
"title":"Senior R&D Engineer – 5G","datePosted":"2026-12-10","description":"<p>Build <b>modems</b>.</p>",
"jobLocation":[{"@type":"Place","address":{"addressLocality":"Bengaluru","addressRegion":"Karnataka",
"addressCountry":"India"}}]}</script>"""


def _radancy_site(pages):
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        return httpx.Response(200, text=pages[url]) if url in pages else httpx.Response(404)
    return httpx.MockTransport(handler)


def test_radancy_reads_the_sitemap_and_then_one_jobs_page(monkeypatch):
    monkeypatch.setattr(S.polite, "transport", _radancy_site({
        "https://careers.arm.com/sitemap.xml": INDEX,
        "https://careers.arm.com/sitemap1.xml": URLSET,
        "https://careers.arm.com/job/bengaluru/senior-r-and-d-engineer-5g/33099/104468020960": JOB,
    }))
    raws = fetch_radancy("careers.arm.com", "Arm")
    assert [(r.title, r.location, r.india_checked, r.external_id) for r in raws] == [
        ("Senior R&D Engineer 5G", "Bengaluru", True, "104468020960"),
        ("Staff Engineer", "Cambridge", False, "104468020961"),
    ]
    assert raws[0].source == "radancy:careers.arm.com" and raws[0].company == "Arm"
    info = raws[0].details()
    assert info["title"] == "Senior R&D Engineer – 5G" and info["location"] == "Bengaluru, Karnataka, India"
    assert info["description"].startswith("Build modems") and info["posted_at"].day == 10


def test_radancy_with_an_empty_or_missing_sitemap_is_an_error_not_an_empty_board(monkeypatch):
    monkeypatch.setattr(S.polite, "transport", _radancy_site({
        "https://careers.arm.com/sitemap.xml": "<urlset></urlset>"}))
    with pytest.raises(DiscoveryError):
        fetch_radancy("careers.arm.com", "Arm")
    monkeypatch.setattr(S.polite, "transport", _radancy_site({}))
    with pytest.raises(DiscoveryError):
        fetch_radancy("careers.arm.com", "Arm")


# ------------------------------------------------------------------ title searches on a company's own site
def _search_site(seen):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.url.query.decode(), request.content.decode()))
        path = request.url.path
        if path.endswith("/jobs") and "wday" in path:
            return httpx.Response(200, json={"jobPostings": [
                {"title": "RF Engineer", "externalPath": "/job/Bengaluru/RF-Engineer_R1", "locationsText": "Bengaluru"}]})
        if path.endswith("/api/pcsx/search"):
            return httpx.Response(200, json={"data": {"positions": [
                {"id": 446700000002, "name": "RF Engineer", "locations": ["Hyderabad, India"],
                 "positionUrl": "/careers/job/446700000002"}]}})
        if path.endswith("/recruitingCEJobRequisitions"):
            return httpx.Response(200, json={"items": [{"requisitionList": [
                {"Id": "77", "Title": "RF Engineer", "PrimaryLocation": "Hyderabad, India"}]}]})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def test_find_by_title_asks_each_sites_own_search(monkeypatch):
    seen = []
    monkeypatch.setattr(S.polite, "transport", _search_site(seen))
    wd = S.find_by_title("workday:acme.wd5/External", "Acme", "RF Engineer")
    assert [(r.title, r.location, r.url) for r in wd] == [
        ("RF Engineer", "Bengaluru", "https://acme.wd5.myworkdayjobs.com/External/job/Bengaluru/RF-Engineer_R1")]
    assert seen[-1][0] == "POST" and '"searchText":"RF Engineer"' in seen[-1][3]
    ef = S.find_by_title("eightfold:qualcomm.com", "Qualcomm", "RF Engineer")
    assert ef[0].url.endswith("/careers/job/446700000002") and ef[0].source == "eightfold:qualcomm.com"
    assert "query=RF+Engineer" in seen[-1][2]
    oc = S.find_by_title("oracle:abc.fa.us2.oraclecloud.com/CX_1", "Abc", "RF Engineer (5G)")
    assert oc[0].url.endswith("/job/77") and "keyword=%22RF%20Engineer%205G%22" in seen[-1][2]
    assert S.find_by_title("greenhouse:acme", "Acme", "RF Engineer") == []  # full boards list everything anyway
