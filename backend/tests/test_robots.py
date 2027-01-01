"""robots.txt and pacing: sites that ask automated tools to stay away are left alone."""

import httpx
import pytest
from sqlalchemy import select

from app.models import User
from app.services import discovery as D
from app.services import robots as R
from app.services import sources as S
from app.services.fetching import PlannedSource, fetch_one
from app.services.source_status import last_run

from .conftest import register
from .test_discovery import TERMS, _prefs, _refresh


def _transport(monkeypatch, handler, robots: dict[str, str | int]):
    """Like test_discovery._mock, but also counts robots.txt requests per host."""
    hits: dict[str, int] = {}

    def wrapped(request):
        if request.url.path == "/robots.txt":
            hits[request.url.host] = hits.get(request.url.host, 0) + 1
            rule = robots.get(request.url.host)
            if isinstance(rule, int):
                return httpx.Response(rule)
            return httpx.Response(200, text=rule) if rule is not None else httpx.Response(404)
        return handler(request)

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(wrapped))
    return hits


def test_rules_follow_rfc_9309():
    r = R.parse(
        """
        # the most specific rule wins
        User-agent: Googlebot
        Disallow: /

        User-agent: *
        Allow: /careers$
        Disallow: /careers
        Disallow: /api/
        Allow: /api/public/
        Disallow: /*.pdf$
        Disallow:
        Crawl-delay: 2
        """,
        S.UA,
    )
    assert r.allowed("/") and r.allowed("/careers") and not r.allowed("/careers/job/1")
    assert not r.allowed("/api/search?q=x") and r.allowed("/api/public/jobs")
    assert not r.allowed("/files/a.pdf") and r.allowed("/files/a.pdf?download=1")
    assert r.crawl_delay == 2
    ours = R.parse("User-agent: *\nDisallow: /\n\nUser-agent: JobTracker\nUser-agent: other\nAllow: /jobs\nDisallow: /\n", S.UA)
    assert ours.allowed("/jobs/1") and not ours.allowed("/about")  # a group naming this app beats '*'
    assert R.parse("User-agent: *\nDisallow: /a\nAllow: /a\n", "x").allowed("/a/b")  # a tie goes to allow
    assert R.parse("Disallow: /\n", "x").allowed("/x")  # rules outside any group don't count
    wd = R.parse("User-agent: *\nDisallow: /HARMAN/\nDisallow: /refreshFacet/\n", "x")
    assert wd.allowed("/harman/") and not wd.allowed("/harman/", ignore_case=True)


def test_sites_that_opt_out_are_left_alone(monkeypatch):
    def handler(request):
        host = request.url.host
        assert host not in ("harman.wd3.myworkdayjobs.com", "apply.careers.microsoft.com"), f"{request.url} was read"
        if host == "www.amazon.jobs":
            return httpx.Response(200, json={"jobs": []})
        if host == "api.lever.co":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    robots = {
        "harman.wd3.myworkdayjobs.com": "User-agent: *\nDisallow: /HARMAN/\nDisallow: /refreshFacet/\n",
        "apply.careers.microsoft.com": "User-agent: *\nDisallow: /api/\n",
        "www.amazon.jobs": "User-agent: AhrefsBot\nDisallow: /\nUser-agent: *\nDisallow: /internal\n",
        "api.lever.co": "User-agent: *\nDisallow: /\n",  # a documented job API: the platform's API terms apply
    }
    hits = _transport(monkeypatch, handler, robots)
    with pytest.raises(S.RobotsDisallowed, match="HARMAN's careers site asks automated tools"):
        S.fetch_workday("harman.wd3/harman", "HARMAN", TERMS)  # Workday site names aren't case-sensitive
    with pytest.raises(S.RobotsDisallowed):
        S.fetch_eightfold("microsoft.com", "Microsoft", TERMS)
    assert S.fetch_amazon(TERMS) == [] and S.fetch_amazon(TERMS) == []
    assert S.fetch_lever("cred", "CRED") == []
    assert hits == {"harman.wd3.myworkdayjobs.com": 1, "apply.careers.microsoft.com": 1, "www.amazon.jobs": 1}  # cached

    res, raws = fetch_one(PlannedSource("workday:harman.wd3/HARMAN", "HARMAN", "harman", "HARMAN"), TERMS, {})
    assert res.skipped == "robots" and not res.ok and "robots.txt" in res.error and raws == []


def test_robots_server_errors_and_crawl_delay(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(S.polite, "MAX_CRAWL_DELAY", 10.0)
    monkeypatch.setattr(S.polite.time, "sleep", lambda s: waits.append(s))
    robots: dict[str, str | int] = {"dell.wd1.myworkdayjobs.com": 503, "feeds.example.org": "User-agent: *\nCrawl-delay: 3\n",
                                    "slow.example.org": "User-agent: *\nCrawl-delay: 600\n"}
    feed = b'<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>'
    hits = _transport(monkeypatch, lambda r: httpx.Response(200, content=feed, headers={"content-type": "application/rss+xml"}), robots)
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])

    res, _ = fetch_one(PlannedSource("workday:dell.wd1/External", "Dell", "dell", "Dell"), TERMS, {})
    assert "server error" in res.error and not res.skipped  # a temporary failure, retried next time
    with pytest.raises(S.RobotsUnavailable):
        S.robots_rules("dell.wd1.myworkdayjobs.com")
    assert hits["dell.wd1.myworkdayjobs.com"] == 1  # remembered for a while instead of asked again at once

    assert S.fetch_rss("https://feeds.example.org/a.rss") == [] and S.fetch_rss("https://feeds.example.org/b.rss") == []
    assert len(waits) == 1 and 2.5 < waits[0] <= 3  # the second request waited for the site's Crawl-delay
    assert S.fetch_rss("https://slow.example.org/a.rss") == [] and S.fetch_rss("https://slow.example.org/b.rss") == []
    assert len(waits) == 2 and 9.5 < waits[1] <= 10  # a check can't wait ten minutes


def test_workday_paths_are_compared_whatever_their_case(monkeypatch):
    """Workday opens a site as /HARMAN/ and as /harman/, so its robots.txt means both."""
    _transport(monkeypatch, lambda r: httpx.Response(200, json={}), {"harman.wd3.myworkdayjobs.com": "User-agent: *\nDisallow: /HARMAN/\n"})
    with S.polite.client() as c:
        with pytest.raises(S.RobotsDisallowed):
            c.get("https://harman.wd3.myworkdayjobs.com/harman/job/1")
        assert c.get("https://harman.wd3.myworkdayjobs.com/other/job/1").status_code == 200


def test_detection_skips_a_platform_that_opts_out(monkeypatch):
    def handler(request):
        assert request.url.host != "apply.workable.com", "Workable was read although its robots.txt says no"
        if request.url.host == "api.smartrecruiters.com" and "/companies/acme/" in request.url.path:
            return httpx.Response(200, json={"totalFound": 3, "content": []})
        return httpx.Response(404)

    _transport(monkeypatch, handler, {"apply.workable.com": "User-agent: *\nDisallow: /api/\n"})
    assert S.detect("acme") == "smartrecruiters:acme"


def test_import_respects_robots(client, h, monkeypatch):
    page = "<html><body><h1>ML Engineer</h1><p>" + "Train models. " * 40 + "</p></body></html>"
    _transport(monkeypatch, lambda r: httpx.Response(200, html=page), {"jobs.example.com": "User-agent: *\nDisallow: /jobs/\n"})
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])
    r = client.post("/api/jobs/import", json={"url": "https://jobs.example.com/jobs/ml"}, headers=h)
    assert r.status_code == 422 and "paste it as text" in r.json()["detail"]
    ok = client.post("/api/jobs/import", json={"url": "https://jobs.example.com/careers/ml", "company": "Example"}, headers=h)
    assert ok.status_code == 200 and ok.json()["title"] == "ML Engineer"


def test_listed_company_without_a_feed_is_not_a_failure(client, monkeypatch, settings):
    settings(adzuna_app_id=None, adzuna_app_key=None)
    _transport(monkeypatch, lambda r: httpx.Response(404), {})
    h = register(client)
    _prefs(client, h, companies=["swiggy"], career_sites=["auto:nosuchco"])
    r = _refresh(client, h)
    by_token = {s["token"]: s for s in r["sources"]}
    assert by_token["auto:swiggy"]["skipped"] == "no_feed" and not by_token["auto:swiggy"]["ok"]
    assert by_token["auto:nosuchco"]["skipped"] is None and "couldn't find" in by_token["auto:nosuchco"]["error"]
    assert r["errors"] == [by_token["auto:nosuchco"]["error"]]  # only the source you added yourself counts as failing
    src = client.get("/api/jobs/sources", headers=h).json()
    swiggy = next(c for c in src["companies"] if c["id"] == "swiggy")
    assert swiggy["sources"][0]["skipped"] == "no_feed" and swiggy["sources"][0]["careers_url"] == "https://careers.swiggy.com/"
    porter = next(c for c in src["companies"] if c["id"] == "porter")
    assert not porter["automatic"] and porter["portal"].startswith("https://www.google.com/search?q=Porter+careers")


def test_every_check_reports_its_status(client, db, monkeypatch, settings):
    """Checks started by the scheduler (not the button) show up as running on the Discover page too."""
    settings(adzuna_app_id=None, adzuna_app_key=None)
    seen: list[str] = []
    h = register(client)
    _prefs(client, h, career_sites=["greenhouse:acme"], companies=[])
    user = db.scalar(select(User))

    def handler(request):
        seen.append((D.CHECKS.status(user.id) or {}).get("state"))
        return httpx.Response(404)

    _transport(monkeypatch, handler, {})
    D.run_discovery(db, user, None)
    assert "running" in seen
    st = client.get("/api/jobs/refresh", headers=h).json()
    assert st["state"] == "done" and st["result"] == {"sources": 1, "failed": 1, "fetched": 0, "added": 0, "ai_scored": 0}


def test_workday_data_centres_share_a_pace_and_a_cool_down(monkeypatch):
    """Twenty companies on wd5 are one set of servers: requests to them are spaced out together. One company that
    rate-limits the app is left alone; once a second one on wd5 does too, the rest of wd5 is left alone, while
    other data centres carry on."""
    waits: list[float] = []
    monkeypatch.setattr(S.polite.time, "sleep", lambda s: waits.append(s))
    monkeypatch.setattr(S.polite, "WORKDAY_INTERVAL", 0.5)
    monkeypatch.setattr(S.polite, "WORKDAY_PAUSE", 30.0)
    robots: dict[str, str | int] = {
        "adobe.wd5.myworkdayjobs.com": 429,
        "dell.wd1.myworkdayjobs.com": 503,
        "salesforce.wd12.myworkdayjobs.com": "User-agent: *\nDisallow: /refreshFacet/\n",
        "capitalone.wd12.myworkdayjobs.com": "User-agent: *\nDisallow: /refreshFacet/\n",
    }
    calls: list[str] = []

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "nvidia.wd5.myworkdayjobs.com":
            return httpx.Response(429)
        return httpx.Response(200, json={"total": 0, "jobPostings": [], "facets": []})

    hits = _transport(monkeypatch, handler, robots)

    def fetch(token, name):
        res, _ = fetch_one(PlannedSource(token, name, name.lower(), name), TERMS, {})
        return res

    res = fetch("workday:adobe.wd5/external_experienced", "Adobe")
    assert "asked the app to slow down (HTTP 429)" in res.error and not res.skipped
    waits.clear()
    res = fetch("workday:nvidia.wd5/External", "NVIDIA")  # one company's 429 doesn't stop the rest of wd5...
    assert "rate-limited" in res.error and calls.count("nvidia.wd5.myworkdayjobs.com") == 2  # asked, retried once
    assert 29 < waits[0] <= 30  # ...but wd5 got a 30-second breather first
    res = fetch("workday:cisco.wd5/Cisco_Careers", "Cisco")  # ...but a second one's does
    assert "Workday's wd5 servers" in res.error
    assert "cisco.wd5.myworkdayjobs.com" not in hits and "cisco.wd5.myworkdayjobs.com" not in calls
    res = fetch("workday:dell.wd1/External", "Dell")
    assert "had a server error (HTTP 503)" in res.error  # a server error isn't a "slow down"

    waits.clear()
    assert S.fetch_workday("salesforce.wd12/External_Career_Site", "Salesforce", TERMS) == []
    assert S.fetch_workday("capitalone.wd12/Capital_One", "Capital One", TERMS) == []
    assert hits["salesforce.wd12.myworkdayjobs.com"] == hits["capitalone.wd12.myworkdayjobs.com"] == 1
    # robots.txt and two searches per company, all in one queue for wd12: each request waited its turn behind the
    # one before (sleep is stubbed out here, so the turns add up)
    assert len(waits) == 5 and all(abs(w - 0.5 * (i + 1)) < 0.05 for i, w in enumerate(waits))


def test_workday_api_429s_pause_the_company_then_the_data_centre(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(S.polite.time, "sleep", lambda s: waits.append(s))
    seen: list[str] = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(429, headers={"Retry-After": "2"})

    _transport(monkeypatch, handler, {})
    with pytest.raises(S.DiscoveryError, match="rate-limited"):
        S.fetch_workday("intel.wd1/External", "Intel", TERMS)
    assert waits == [2.0] and seen == ["intel.wd1.myworkdayjobs.com"] * 2  # waited once, then gave up
    with pytest.raises(S.SlowDown):  # Intel is left alone for a while
        S.fetch_workday("intel.wd1/Intel_Professionals", "Intel", TERMS)
    with pytest.raises(S.DiscoveryError, match="rate-limited"):  # Micron is still asked: one 429 isn't wd1's verdict
        S.fetch_workday("micron.wd1/External", "Micron", TERMS)
    with pytest.raises(S.SlowDown, match="Workday's wd1 servers"):  # after a second company's 429, it is
        S.fetch_workday("amat.wd1/External", "AMAT", TERMS)
    assert seen.count("intel.wd1.myworkdayjobs.com") == 2 and seen.count("amat.wd1.myworkdayjobs.com") == 0


CHALLENGE = ('<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>'
             '<script src="/cdn-cgi/challenge-platform/h/b/orchestrate/chl_page/v1?ray=1"></script>'
             '<form action="/?__cf_chl_rt_tk=abc"></form></body></html>')


def test_a_bot_check_is_told_apart_from_a_rate_limit():
    html = {"content-type": "text/html; charset=UTF-8"}
    assert S.polite.bot_check(httpx.Response(429, headers={"cf-mitigated": "challenge"}))
    assert S.polite.bot_check(httpx.Response(403, html=CHALLENGE, headers=html))
    assert not S.polite.bot_check(httpx.Response(429, json={"error": "Too many requests"}))  # a plain rate limit
    assert not S.polite.bot_check(httpx.Response(403, html="<h1>Forbidden</h1>", headers=html))
    assert not S.polite.bot_check(httpx.Response(200, html=CHALLENGE, headers=html))  # a page about challenges


def test_a_bot_check_leaves_only_that_site_alone_for_hours(monkeypatch):
    monkeypatch.setattr(S.polite.time, "sleep", lambda s: pytest.fail("a bot check isn't waited out"))
    seen: list[str] = []

    def handler(request):
        seen.append(request.url.host)
        if request.url.host.startswith("intel."):
            return httpx.Response(429, html=CHALLENGE, headers={"content-type": "text/html"})
        return httpx.Response(200, json={"total": 0, "jobPostings": [], "facets": []})

    _transport(monkeypatch, handler, {})
    with pytest.raises(S.BotCheck, match="answered with a bot check"):
        S.fetch_workday("intel.wd1/External", "Intel", TERMS)
    with pytest.raises(S.BotCheck):  # Intel isn't asked again for hours
        S.fetch_workday("intel.wd1/Intel_Professionals", "Intel", TERMS)
    assert S.fetch_workday("micron.wd1/External", "Micron", TERMS) == []  # the rest of wd1 is read as usual
    assert S.fetch_workday("amat.wd1/External", "AMAT", TERMS) == []
    assert seen.count("intel.wd1.myworkdayjobs.com") == 1


def test_a_bot_check_on_robots_txt_is_a_bot_check(monkeypatch):
    def wrapped(request):
        return httpx.Response(403, html=CHALLENGE, headers={"content-type": "text/html", "cf-mitigated": "challenge"})

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(wrapped))
    with pytest.raises(S.BotCheck):
        S.robots_rules("jobs.example.com")


def test_a_check_counts_what_it_read_and_what_failed():
    run = last_run({"ran_at": "x", "sources": [
        {"ok": False, "error": "intel.wd1.myworkdayjobs.com answered with a bot check instead of its jobs."},
        {"ok": False, "skipped": "robots"}, {"ok": False, "skipped": "no_feed"}, {"ok": True}]})
    assert {k: run[k] for k in ("read", "failed", "opted_out", "no_feed")} == {"read": 1, "failed": 1, "opted_out": 1, "no_feed": 1}
