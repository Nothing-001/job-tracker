"""The source registry (every source, read or not, with its status and numbers), per-source check counts, and the
unified job store: the same job from two sources, and jobs put up again after they closed."""

import httpx
from sqlalchemy import select

from app.models import JobPosting, SourceStat, User, utcnow
from app.ratelimit import limiter
from app.services import postings
from app.services import sources as S
from app.services.fetching import SourceResult
from app.services.postings import dedupe_key
from app.services.registry import BOARDS, REGISTRY, record_checks

from .conftest import register
from .test_discovery import RECENT, _prefs, _refresh, board_handler


def _registry(client, h):
    r = client.get("/api/jobs/sources/registry", headers=h)
    assert r.status_code == 200, r.text
    return {e["id"]: e for e in r.json()["entries"]}


def test_every_source_named_in_the_brief_is_in_the_registry():
    ids = {e.id for e in REGISTRY}
    for wanted in ("linkedin", "naukri", "indeed", "glassdoor", "instahyre", "cutshort", "hirist", "wellfound", "yc",
                   "greenhouse", "lever", "ashby", "workday", "recruitee", "personio", "breezy", "teamtailor", "rippling",
                   "apify", "apify_scrapers", "remoteok", "jobicy", "wwr", "rss", "remotive"):
        assert wanted in ids, wanted
    for e in REGISTRY:  # nothing unread without a reason
        assert e.kinds or e.reason, e.id
    assert {b.id for b in BOARDS} <= ids


def test_telegram_and_whatsapp_are_listed_as_not_read_with_the_reason(client):
    reg = _registry(client, register(client))
    for sid, word in (("telegram", "terms"), ("whatsapp", "terms")):
        assert reg[sid]["status"] == "unsupported" and word in reg[sid]["reason"], sid
        assert "Import a job" in reg[sid]["reason"]


def test_registry_statuses_before_and_after_a_check(client, monkeypatch, settings):
    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(board_handler))
    settings(adzuna_app_id="aid", adzuna_app_key="akey", jooble_api_key=None, apify_token=None)
    h = register(client)
    _prefs(client, h, remote_ok=False)
    reg = _registry(client, h)
    assert reg["linkedin"]["status"] == "alerts" and "terms" in reg["linkedin"]["reason"]
    assert reg["remotive"]["status"] == "unsupported" and "robots.txt" in reg["remotive"]["reason"]
    assert reg["apify"]["status"] == "needs_key" and reg["jooble"]["status"] == "needs_key"
    assert reg["remoteok"]["status"] == "off"  # turned off by _prefs
    assert reg["greenhouse"]["status"] == "waiting" and reg["greenhouse"]["sources"] == 1
    assert reg["workday"]["status"] == "off"  # no selected company uses it

    _refresh(client, h)
    reg = _registry(client, h)
    gh = reg["greenhouse"]
    assert gh["status"] == "working" and gh["jobs"] == 1 and gh["error_rate"] == 0.0 and gh["last_ok_at"]
    assert reg["adzuna"]["status"] == "working" and reg["adzuna"]["jobs"] == 1


def test_failing_and_blocked_sources_are_reported(client, monkeypatch, settings):
    def handler(request):
        if "lever" in request.url.host:
            return httpx.Response(503, text="<title>Just a moment...</title>")
        return board_handler(request)

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(handler))
    settings(adzuna_app_id=None, jooble_api_key=None)
    h = register(client)
    _prefs(client, h)
    _refresh(client, h)
    lever = _registry(client, h)["lever"]
    assert lever["status"] in ("blocked", "failing") and lever["error_rate"] == 1.0 and lever["last_error"]


def test_record_checks_counts_and_error_rate(db):
    user = User(email="r@x.io", name="R", password_hash="x")
    db.add(user)
    db.flush()
    ok = SourceResult("greenhouse:acme", "Acme", None, ok=True, fetched=5, kept=2)
    bad = SourceResult("greenhouse:acme", "Acme", None, error="Greenhouse board 'acme': returned 500.")
    auto = SourceResult("auto:beta", "Beta", "beta", ok=True, fetched=1)
    none = SourceResult("auto:gamma", "Gamma", "gamma", skipped="no_feed")
    for results in ([ok], [bad], [ok, auto, none]):
        record_checks(db, user, results, {"auto:beta": {"to": "lever:beta"}})
    rows = {s.source: s for s in db.scalars(select(SourceStat).where(SourceStat.user_id == user.id))}
    assert set(rows) == {"greenhouse:acme", "lever:beta"}  # auto: counts under the board found; no feed: not counted
    acme = rows["greenhouse:acme"]
    assert (acme.checks, acme.failures, acme.recent, acme.last_kept) == (3, 1, [1, 0, 1], 2)
    assert acme.last_error.endswith("returned 500.") and acme.last_ok_at >= acme.last_error_at
    record_checks(db, user, [ok])  # the next check doesn't read Beta: it's off the list, or no longer ticked
    assert list(db.scalars(select(SourceStat.source).where(SourceStat.user_id == user.id))) == ["greenhouse:acme"]


def test_the_same_job_from_two_sources_is_stored_once_and_both_are_noted(client, db, monkeypatch, settings):
    """Adzuna lists the Greenhouse job too (same company, title and place): one posting, with Adzuna in also_on."""

    def handler(request):
        if request.url.host == "api.adzuna.com":
            return httpx.Response(200, json={"results": [
                {"id": 1, "title": "Software Engineer, New Grad", "company": {"display_name": "Acme Corp"},
                 "location": {"display_name": "Noida, India"}, "description": "x", "redirect_url": "https://adzuna.in/1",
                 "created": RECENT}]})
        return board_handler(request)

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(handler))
    settings(adzuna_app_id="aid", adzuna_app_key="akey", jooble_api_key=None)
    h = register(client)
    _prefs(client, h, career_sites=["greenhouse:acme"])
    _refresh(client, h)
    same = select(JobPosting).where(JobPosting.title == "Software Engineer, New Grad")
    rows = db.scalars(same).all()
    assert len(rows) == 1 and rows[0].source == "greenhouse:acme" and rows[0].also_on == ["adzuna"]
    limiter.reset()
    _refresh(client, h)  # seen again: nothing added, also_on unchanged
    db.expire_all()
    [row] = db.scalars(same).all()
    assert row.also_on == ["adzuna"]
    reg = _registry(client, h)
    assert reg["adzuna"]["also_listed"] == 1 and reg["adzuna"]["jobs"] == 0 and reg["greenhouse"]["jobs"] == 1


def test_a_job_put_up_again_after_it_closed_links_to_the_old_posting(db):
    user = User(email="p@x.io", name="P", password_hash="x")
    db.add(user)
    db.flush()
    old = JobPosting(user_id=user.id, source="greenhouse:acme", dedupe_key="acme|sde|noida", title="SDE", company="Acme",
                     location="Noida", url="https://boards.greenhouse.io/acme/jobs/1", closed_at=utcnow(), closed_by="check")
    db.add(old)
    db.flush()
    ix = postings.PostingIndex.load(db, user)
    raw = S.RawPosting(source="greenhouse:acme", title="SDE", company="Acme", location="Noida, India",
                       url="https://boards.greenhouse.io/acme/jobs/2")
    key = postings.dedupe_key(raw.company, raw.title, raw.location, raw.url)
    assert not ix.known(raw, key)
    new = postings.store(db, user, raw, key, ix)
    db.flush()
    assert new.repost_of == old.id


def test_link_keys_keep_job_ids_but_drop_tracking():
    k = postings.url_key
    assert k("https://in.indeed.com/rc/clk?jk=a1&from=ja") != k("https://in.indeed.com/rc/clk?jk=b2&from=ja")
    assert k("https://www.acme.com/jobs/1/?utm_source=x") == k("http://acme.com/jobs/1#apply")
    assert k("https://acme.com/careers?gh_jid=7&utm=x") == "acme.com/careers?gh_jid=7"
    form = "https://job-boards.greenhouse.io/embed/job_app?for={}&token={}"
    assert k(form.format("acme", 7)) != k(form.format("beta", 8))  # Greenhouse's form in a page of the company's own
    assert k("https://acme.com/jobs/1?token=a1b2") == k("https://acme.com/jobs/1?token=c3d4")  # anywhere else it says who was sent the link


def test_jobs_without_a_company_keep_their_job_id_in_the_key():
    a = dedupe_key("", "", None, "https://in.indeed.com/rc/clk?jk=111&from=alert")
    b = dedupe_key("", "", None, "https://in.indeed.com/rc/clk?jk=222&from=alert")
    assert a != b and a == dedupe_key("", "", None, "https://www.in.indeed.com/rc/clk?jk=111")
