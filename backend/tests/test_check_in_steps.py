"""A check saves as it goes, so the rest of the app can save too.

SQLite lets one connection write at a time. A check used to store its new jobs and then keep that transaction open
while it looked jobs up on their sites and waited for the AI, so anything you saved meanwhile had to wait, and failed
after 30 seconds."""

from dataclasses import replace

import httpx
import pytest
from sqlalchemy import select, text

from app.models import JobPosting, ResumeVersion, User, utcnow
from app.services import alerts, closing, webpush
from app.services import discovery as D
from app.services import sources as S
from app.services.fetching import SourceResult
from app.services.sources import RawPosting

from .conftest import JobsAI, register
from .test_closing import _listing, _posting, _run
from .test_discovery import _prefs
from .test_notifications import _subscribe

GH = "greenhouse:acme"
GH_URL = "https://job-boards.greenhouse.io/acme/jobs/{}"


@pytest.fixture
def me(client, db):
    h = register(client)
    uid = db.scalar(select(User.id))
    client.post("/api/resumes", json={"name": "Main", "content": "Python SQL backend APIs"}, headers=h)
    _prefs(client, h, career_sites=["greenhouse:acme"], use_adzuna=False)
    return h, uid


@pytest.fixture
def save_elsewhere(session_factory, me):
    """Save something from another connection, as the website does, without waiting for long. Fails if it can't."""
    _, uid = me
    done: list[str] = []

    def save(what: str) -> None:
        with session_factory() as other:
            if other.get_bind().dialect.name == "sqlite":
                other.execute(text("PRAGMA busy_timeout=200"))
            other.add(ResumeVersion(user_id=uid, name=what, content="x"))
            other.commit()  # "database is locked" while another connection has unsaved changes
        done.append(what)

    save.done = done
    return save


def _finds(monkeypatch, *raws, token=GH):
    monkeypatch.setattr(D, "fetch_all", lambda *a: [(SourceResult(token, "Acme", None, ok=True, fetched=len(raws)), list(raws))])


def _raw(n, title="Software Engineer"):
    return RawPosting(GH, f"{title}, Team {chr(65 + n)}", "Acme", "Bengaluru, India", GH_URL.format(n), "Python APIs, 0-1 years")


class WatchedAI(JobsAI):
    """Runs `before(what it's asked to do)` first."""

    def __init__(self, before):
        super().__init__()
        self.before = before

    def complete_json(self, system, prompt, schema, **kw):
        out = super().complete_json(system, prompt, schema, **kw)
        self.before(self.asked[-1][0])
        return out


def test_new_jobs_hidden_for_the_years_they_ask_for_are_not_counted_as_new(me, db, session_factory, monkeypatch):
    _finds(monkeypatch, _raw(1), replace(_raw(2), description="Python APIs, 5+ years of experience"))
    with session_factory() as s:
        result = D.run_discovery(s, s.get(User, me[1]), None)
    assert result.added == 1 and (result.sources[0]["kept"], result.sources[0]["dropped"]) == (1, {"level": 1})
    assert len(db.scalars(select(JobPosting)).all()) == 2  # stored all the same, for when you want to see it


# ------------------------------------------------------------------ nothing is left unsaved while something is asked
def test_you_can_save_while_a_check_asks_sites_and_the_ai(me, db, session_factory, monkeypatch, save_elsewhere):
    _, uid = me
    gone = JobPosting(user_id=uid, source=GH, url=GH_URL.format(99), title="Data Engineer", company="Acme", dedupe_key="old",
                      location="Bengaluru, India", fetched_at=utcnow(), missed=1)  # missing once: this check looks it up
    listed = JobPosting(user_id=uid, source="serpapi", url="https://freshershunt.in/acme/", title="ML Engineer", company="Acme",
                        dedupe_key="blog", location="Bengaluru, India", fetched_at=utcnow(), keyword_score=1)
    db.add_all([gone, listed])
    db.commit()

    def handler(request):
        if request.url.path.endswith("/jobs/99"):
            save_elsewhere("during a lookup")
        if request.url.path == "/acme/":
            save_elsewhere("while a job blog is read")
        return httpx.Response(404)

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(handler))
    _finds(monkeypatch, _raw(1), _raw(2))
    with session_factory() as s:
        result = D.run_discovery(s, s.get(User, uid), WatchedAI(save_elsewhere))
    assert save_elsewhere.done == ["during a lookup", "while a job blog is read", "titles", "review", "pay"]
    assert result.added == 2 and result.ai_scored == 3  # the job that closed isn't reviewed
    db.expire_all()
    assert db.get(JobPosting, gone.id).closed_by == "check"


def test_each_answer_of_the_ai_is_saved_before_the_next_is_asked_for(me, db, session_factory, monkeypatch):
    _, uid = me
    seen = []

    def look(asked):
        with session_factory() as other:
            jobs = other.scalars(select(JobPosting)).all()
            seen.append((asked, *(sum(x is not None for x in xs) for xs in zip(*((p.title_score, p.ai_score, p.pay) for p in jobs), strict=True))))

    _finds(monkeypatch, *[_raw(n) for n in range(8)])
    with session_factory() as s:
        assert D.run_discovery(s, s.get(User, uid), WatchedAI(look)).ai_scored == 8
    # Looked at, reviewed and priced: the first six show on Discover while the last two are being read.
    assert seen == [("titles", 0, 0, 0), ("review", 8, 0, 0), ("review", 8, 6, 0), ("pay", 8, 8, 0)]


def test_a_check_that_fails_later_keeps_the_jobs_it_found(me, db, session_factory, monkeypatch):
    _, uid = me
    _finds(monkeypatch, _raw(1), _raw(2))
    monkeypatch.setattr(closing, "track", lambda *a, **kw: 1 / 0)
    with session_factory() as s, pytest.raises(ZeroDivisionError):
        D.run_discovery(s, s.get(User, uid), None)
    assert len(db.scalars(select(JobPosting.id)).all()) == 2


def test_an_alert_is_saved_before_your_devices_are_told(client, me, db, monkeypatch, save_elsewhere):
    h, uid = me
    _subscribe(client, h)

    class Accepted:
        status_code, text = 201, ""

    monkeypatch.setattr(webpush.httpx, "post", lambda *a, **kw: save_elsewhere("during a notification") or Accepted())
    a = alerts.open_alert(db, db.get(User, uid), "backup", "A database backup failed", "Disk full")
    assert save_elsewhere.done == ["during a notification"] and a.notified_at is not None


# ------------------------------------------------------------------ what you say while a check runs
@pytest.mark.parametrize(("closed", "by"), [(False, "open"), (True, "you")])
def test_what_you_say_during_a_check_counts_for_more_than_its_answer(client, me, db, closed, by):
    h, uid = me
    user = db.get(User, uid)
    p = _posting(db, user, GH, GH_URL.format(1), missed=1)

    def lookup(source, url, external_id=None):  # while the board is asked, you say so yourself on Discover
        assert client.put(f"/api/jobs/{p.id}/closed", json={"closed": closed}, headers=h).status_code == 200
        return False

    _run(db, user, _listing(GH, _raw(2)), lookup=lookup)
    db.commit()
    db.expire_all()
    assert p.closed_by == by and bool(p.closed_at) is closed


# ------------------------------------------------------------------ lookups go where they can help
def test_only_jobs_you_can_see_are_looked_up(client, me, db):
    """With remote roles off, stored remote jobs aren't shown. They used to take 15 of the 40 lookups of every check."""
    h, uid = me
    _prefs(client, h, remote_ok=False, locations=["Bengaluru"])
    user = db.get(User, uid)
    link = "https://himalayas.app/companies/acme/jobs/{}"
    _posting(db, user, "himalayas", link.format("hidden"), title="Backend Engineer", location="Remote (India)")
    saved = _posting(db, user, "himalayas", link.format("saved"), title="ML Engineer", location="Remote (India)", status="saved")
    shown = _posting(db, user, "himalayas", link.format("shown"), title="Data Engineer", location="Bengaluru")
    imported = _posting(db, user, "manual", link.format("imported"), title="Whatever", location="Mars")
    asked = []
    r = _run(db, user, lookup=lambda source, url, eid=None: asked.append(url))
    assert sorted(asked) == sorted([saved.url, shown.url, imported.url]) and r["looked_up"] == 3


def test_a_site_that_never_answers_is_asked_about_one_job_until_it_does(me, db):
    _, uid = me
    user = db.get(User, uid)
    for n in range(8):
        _posting(db, user, "himalayas", f"https://himalayas.app/companies/acme/jobs/{n}", title=f"Engineer, Team {chr(65 + n)}")
    asked, answer = [], [None]

    def lookup(source, url, external_id=None):
        asked.append(url)
        return answer[0]

    def check(hours, silent=()):
        asked.clear()
        r = closing.track(db, user, [], now=utcnow().replace(year=2030) + closing.timedelta(hours=hours), lookup=lookup,
                          silent=silent, resting=lambda _s, _u: False)
        return len(asked), r["silent"]

    assert check(0) == (8, ["himalayas.app"])  # nothing but bot checks and errors
    assert check(24, ["himalayas.app"]) == (1, ["himalayas.app"])  # one try, still nothing
    answer[0] = True
    assert check(48, ["himalayas.app"]) == (1, [])  # it answers again
    assert check(72) == (8, [])


def test_the_next_check_knows_which_sites_were_silent(me, db, session_factory, monkeypatch):
    _, uid = me
    given = []
    real = closing.track

    def track(*a, **kw):
        given.append(kw.get("silent"))
        return {**real(*a, **kw), "silent": ["himalayas.app"]}

    monkeypatch.setattr(closing, "track", track)
    _finds(monkeypatch, _raw(1))
    for _ in range(2):
        with session_factory() as s:
            D.run_discovery(s, s.get(User, uid), None)
    assert given == [None, ["himalayas.app"]]
