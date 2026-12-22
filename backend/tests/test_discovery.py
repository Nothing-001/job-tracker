import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.services import sources as S

from .conftest import FakeLLM, register

NOW = datetime.now(UTC)
RECENT = (NOW - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
RECENT_MS = int((NOW - timedelta(days=3)).timestamp() * 1000)


def board_handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if url.startswith("https://boards-api.greenhouse.io/v1/boards/acme/jobs"):
        return httpx.Response(200, json={"jobs": [
            {"id": 1, "title": "Software Engineer, New Grad", "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
             "location": {"name": "Noida, India"}, "updated_at": RECENT,
             "content": "&lt;p&gt;Python, C++, distributed systems, reinforcement learning&lt;/p&gt;"},
            {"id": 2, "title": "Account Executive", "absolute_url": "https://x/2", "location": {"name": "Noida"}, "content": ""},
            {"id": 3, "title": "Senior Software Engineer", "absolute_url": "https://x/3", "location": {"name": "Noida"}, "content": ""},
            {"id": 4, "title": "Software Engineer", "absolute_url": "https://x/4", "location": {"name": "Berlin, Germany"}, "content": ""},
        ]})
    if url.startswith("https://boards-api.greenhouse.io/v1/boards/acme"):
        return httpx.Response(200, json={"name": "Acme Corp"})
    if url.startswith("https://boards-api.greenhouse.io/v1/boards/"):
        return httpx.Response(404, json={})
    if url.startswith("https://api.lever.co/v0/postings/beta"):
        return httpx.Response(200, json=[{"id": "L1", "text": "Machine Learning Engineer Intern", "hostedUrl": "https://jobs.lever.co/beta/L1",
                                          "categories": {"location": "Bengaluru"}, "descriptionPlain": "PyTorch, RL, Python",
                                          "lists": [{"text": "Requirements", "content": "<li>Python</li>"}], "createdAt": RECENT_MS}])
    if url.startswith("https://api.adzuna.com/"):
        assert request.url.params["app_id"] == "aid"
        return httpx.Response(200, json={"results": [
            {"id": 9, "title": "<strong>Software</strong> Developer", "company": {"display_name": "Paytm"},
             "location": {"display_name": "Noida, Uttar Pradesh"}, "description": "Java, Spring, SQL", "redirect_url": "https://adzuna.in/x/9",
             "created": RECENT}]})
    return httpx.Response(404)


@pytest.fixture()
def boards(monkeypatch, settings):
    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(board_handler))
    settings(adzuna_app_id="aid", adzuna_app_key="akey", jooble_api_key=None)


class MatchAI(FakeLLM):
    def complete_json(self, system, prompt, schema, **kw):
        if "jobs" in schema["properties"]:
            import re
            ids = re.findall(r"job id=(\d+)", prompt)
            return {"jobs": [{"id": i, "score": 91 if n == 0 else 40, "summary": "Strong overlap", "reasons": ["Python"], "gaps": []}
                             for n, i in enumerate(ids)]}
        if "description" in schema["properties"]:
            return {"title": "Backend Engineer", "company": "Razorpay", "location": "Bengaluru", "description": "Go, Kubernetes, payments"}
        return super().complete_json(system, prompt, schema)


FEEDS_OFF = {f"use_{b}": False for b in ("hn", "himalayas", "remoteok", "jobicy", "wwr", "arbeitnow")}


def _prefs(client, h, **kw):
    body = {"roles": ["software engineer"], "locations": ["Noida", "India"], "greenhouse_boards": ["acme"],
            "lever_sites": ["beta"], "use_adzuna": True, "companies": [], **FEEDS_OFF, **kw}
    r = client.put("/api/settings/preferences", json=body, headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _refresh(client, h):
    r = client.post("/api/jobs/refresh?wait=true", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def test_refresh_filters_dedupes_and_scores(client, boards):
    h = register(client)
    client.post("/api/resumes", json={"name": "base", "content": "Python C++ reinforcement learning PyTorch"}, headers=h)
    prefs = _prefs(client, h)
    assert prefs["career_sites"] == ["greenhouse:acme", "lever:beta"] and "greenhouse_boards" not in prefs
    r = _refresh(client, h)
    assert r["errors"] == [] and r["added"] == 3  # new-grad SWE (Noida), ML intern (Bengaluru), Paytm (Adzuna)
    jobs = client.get("/api/jobs", headers=h).json()["items"]
    titles = [j["title"] for j in jobs]
    assert "Account Executive" not in titles and "Senior Software Engineer" not in titles
    assert all(j["location"] != "Berlin, Germany" for j in jobs)
    acme = next(j for j in jobs if j["company"] == "Acme Corp")
    assert "reinforcement learning" in acme["description"] and acme["score"] > 0 and acme["source_label"] == "Greenhouse"
    assert next(j for j in jobs if j["source"] == "adzuna")["title"] == "Software Developer"  # tags stripped
    report = {s["token"]: s for s in r["sources"]}
    assert report["greenhouse:acme"]["fetched"] == 4 and report["greenhouse:acme"]["kept"] == 1
    from app.ratelimit import limiter
    limiter.reset()
    assert _refresh(client, h)["added"] == 0  # nothing duplicated


def test_ai_rerank_and_add_to_pipeline(client, boards):
    from app.llm import get_llm
    from app.main import app

    app.dependency_overrides[get_llm] = lambda: MatchAI()
    h = register(client)
    client.post("/api/resumes", json={"name": "base", "content": "Python C++ reinforcement learning"}, headers=h)
    _prefs(client, h)
    r = _refresh(client, h)
    assert r["ai_scored"] == 3
    top = client.get("/api/jobs", headers=h).json()["items"][0]
    assert top["ai_score"] == 91 and top["score"] == 91 and top["ai_reasons"] == ["Python"]
    app_ = client.post(f"/api/jobs/{top['id']}/add", headers=h).json()
    detail = client.get(f"/api/applications/{app_['id']}", headers=h).json()
    assert detail["status"] == "wishlist" and detail["job_url"] == top["url"] and detail["jd_text"]
    assert client.get("/api/jobs?status=added", headers=h).json()["items"][0]["application_id"] == app_["id"]
    other = client.get("/api/jobs", headers=h).json()["items"][0]
    assert client.patch(f"/api/jobs/{other['id']}", json={"status": "dismissed"}, headers=h).json()["status"] == "dismissed"


def test_missing_board_is_reported_not_fatal(client, boards):
    h = register(client)
    _prefs(client, h, greenhouse_boards=["doesnotexist"], lever_sites=[])
    r = _refresh(client, h)
    assert any("doesnotexist" in e for e in r["errors"]) and r["added"] == 1  # Adzuna still worked
    src = client.get("/api/jobs/sources", headers=h).json()
    bad = next(c for c in src["custom"] if c["token"] == "greenhouse:doesnotexist")
    assert bad["ok"] is False and "not found" in bad["error"]


def test_background_refresh_reports_progress(client, boards):
    from app.services import discovery as D

    h = register(client)
    _prefs(client, h)
    user_id = client.get("/api/auth/me", headers=h).json()["id"]
    # (The test database is a single shared connection, so nothing else may touch it while the check runs.)
    r = client.post("/api/jobs/refresh", headers=h)
    D.wait_for_discovery(user_id, timeout=20)
    assert r.status_code == 202 and r.json()["state"] in ("running", "done")
    st = client.get("/api/jobs/refresh", headers=h).json()
    assert st["state"] == "done" and st["result"]["added"] == 3
    assert client.get("/api/jobs/sources", headers=h).json()["last_run"]["added"] == 3


def test_import_from_text_with_ai(client):
    from app.llm import get_llm
    from app.main import app

    app.dependency_overrides[get_llm] = lambda: MatchAI()
    h = register(client)
    text = "Backend Engineer at Razorpay\n" + "We build payments infrastructure in Go and Kubernetes. " * 5
    p = client.post("/api/jobs/import", json={"text": text}, headers=h).json()
    assert (p["title"], p["company"], p["location"]) == ("Backend Engineer", "Razorpay", "Bengaluru")


def test_import_url_guards(client, monkeypatch):
    h = register(client)
    page = "<html><body><h1>ML Engineer</h1><p>" + ("Train models with PyTorch. " * 30) + "</p></body></html>"

    def handler(request):
        if request.url.host == "jobs.example.com":
            return httpx.Response(200, html=page)
        if request.url.host == "short.example.com":
            return httpx.Response(302, headers={"location": "http://internal.example/admin"})
        return httpx.Response(404)

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(handler))
    ips = {"jobs.example.com": "93.184.216.34", "short.example.com": "93.184.216.35", "internal.example": "10.0.0.5", "localtest.me": "127.0.0.1"}
    monkeypatch.setattr(S.polite, "_resolve", lambda host: [ips[host]])

    ok = client.post("/api/jobs/import", json={"url": "https://jobs.example.com/ml", "company": "Example"}, headers=h)
    assert ok.status_code == 200 and ok.json()["title"] == "ML Engineer" and ok.json()["company"] == "Example"
    for url, words in [("http://localtest.me/", "private"), ("https://short.example.com/x", "private"),
                       ("https://www.linkedin.com/jobs/view/1", "paste"), ("ftp://jobs.example.com/x", "http")]:
        r = client.post("/api/jobs/import", json={"url": url}, headers=h)
        assert r.status_code == 422 and words in str(r.json()["detail"]).lower(), (url, r.json())


# ------------------------------------------------------------------ parsing and filtering
def test_parse_source_links_and_names():
    cases = {
        "https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced/job/Noida/SWE_R1": "workday:adobe.wd5/external_experienced",
        "wd3.myworkdaysite.com/recruiting/acme/External": "workday:wd3.myworkdaysite.com/acme/External",
        "https://jobs.lever.co/cred/abc-123": "lever:cred",
        "https://boards.greenhouse.io/embed/job_board?for=stripe": "greenhouse:stripe",
        "https://job-boards.greenhouse.io/anthropic/jobs/1": "greenhouse:anthropic",
        "jobs.ashbyhq.com/openai": "ashby:openai",
        "https://jobs.smartrecruiters.com/BoschGroup/743999": "smartrecruiters:BoschGroup",
        "https://apply.workable.com/huggingface/j/ABC/": "workable:huggingface",
        "https://apply.careers.microsoft.com/careers?domain=microsoft.com": "eightfold:microsoft.com",
        "https://www.amazon.jobs/en/jobs/123": "amazon",
        "lever:CRED": "lever:cred",
        "Tower Research": "auto:tower-research",
    }
    for text, token in cases.items():
        assert S.parse_source(text) == token, text
    for bad, words in [("https://www.naukri.com/job-listings-x", "alert"), ("https://careers.google.com/", "platform"),
                       ("ftp://x.com/a", "http"), ("https://evil.wd5.myworkdayjobs.com.attacker.net/x", "platform")]:
        with pytest.raises(ValueError, match=words):
            S.parse_source(bad)
    with pytest.raises(ValueError):
        S.workday_site("127.0.0.1/site")


def test_origin_comes_from_the_platform_list_the_filters_use():
    """Discover's "where from" filter follows COMPANY_KINDS, so a new platform needs adding in one place only."""
    from app.services.filters import COMPANY_KINDS, origin_of

    assert all(origin_of(f"{kind}:acme") == "company" for kind in COMPANY_KINDS)
    assert origin_of("workday:acme.wd5/External") == "company" and origin_of("amazon") == "company"
    assert origin_of("alert:linkedin") == "alerts" and origin_of("email") == "alerts"
    assert {origin_of(s) for s in ("adzuna", "jooble", "himalayas", "hn", "rss:https://x.example/feed", "manual")} == {"boards"}


def test_postings_carry_their_origin(client):
    from .conftest import register

    h = register(client)
    # an imported job has no platform: it is listed with the boards
    r = client.post("/api/jobs/import", json={"text": "Software Engineer\n" + "Build and ship Python services. " * 8,
                                                "company": "Acme"}, headers=h)
    assert r.status_code == 200 and r.json()["origin"] == "boards"


def test_location_level_and_age_filters():
    from app.services.filters import location_ok, passes_filters
    from app.user_settings import Preferences

    ncr = Preferences(locations=["Noida"], remote_ok=False)
    assert location_ok("Gurgaon, Haryana", ncr) and location_ok("New Delhi", ncr) and not location_ok("Pune", ncr)
    india = Preferences(locations=["India"], remote_ok=True)
    assert location_ok("Bengaluru, KA, IN", india) and location_ok("IN, KA, Bangalore", india)
    assert not location_ok("Indianapolis, IN", india) and not location_ok("Remote - US", india)
    assert location_ok("Remote", india) and location_ok("Remote (Worldwide)", india)
    assert location_ok("", india) and location_ok("3 Locations", india, india_checked=True)
    fresher = Preferences(level="fresher", roles=["software engineer"])
    raw = lambda title, **kw: S.RawPosting(source="lever:x", title=title, company="X", location="Noida", **kw)  # noqa: E731
    assert passes_filters(raw("Software Engineer"), fresher, True)
    assert not passes_filters(raw("Software Engineer II"), fresher, True) and not passes_filters(raw("SDE-2"), fresher, True)
    assert not passes_filters(raw("Software Engineer", posted_at=datetime.now() - timedelta(days=90)), fresher, True)
    assert passes_filters(raw("Firmware Engineer"), fresher, True) and not passes_filters(raw("Office Manager"), fresher, True)


def test_legacy_preferences_are_folded_in(client, db):
    from app.models import UserSettings
    from app.user_settings import preferences_of

    h = register(client)
    user_id = client.get("/api/auth/me", headers=h).json()["id"]
    from app.models import User
    db.add(UserSettings(user_id=user_id, profile={}, answers=[], preferences={"greenhouse_boards": ["acme"], "lever_sites": ["beta"]}))
    db.commit()
    prefs = preferences_of(db, db.get(User, user_id))
    assert prefs.career_sites == ["greenhouse:acme", "lever:beta"] and len(prefs.companies) > 50  # defaults apply
    got = client.get("/api/settings", headers=h).json()["preferences"]
    assert got["career_sites"] == ["greenhouse:acme", "lever:beta"] and "lever_sites" not in got


# ------------------------------------------------------------------ individual sources
def _mock(monkeypatch, handler, robots: dict[str, str | int] | None = None):
    """Route requests to `handler`. robots.txt is answered here: `robots` maps a host to its file (or to an HTTP
    status); other hosts have none (404). `calls` records everything except robots.txt requests."""
    calls = []

    def wrapped(request):
        if request.url.path == "/robots.txt":
            rule = (robots or {}).get(request.url.host)
            if isinstance(rule, int):
                return httpx.Response(rule)
            return httpx.Response(200, text=rule) if rule is not None else httpx.Response(404)
        calls.append(request)
        return handler(request)

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(wrapped))
    return calls


TERMS = S.SearchTerms(queries=["software engineer"], places=["Noida"], india=True, remote_ok=True)


def test_workday_uses_india_facet_pages_and_details(monkeypatch):
    facets = [
        {"facetParameter": "jobFamilyGroup", "values": [{"descriptor": "Engineering", "id": "eng", "count": 50}]},
        {"facetParameter": "locationMainGroup", "values": [
            {"facetParameter": "locationCountry", "values": [{"descriptor": "United States of America", "id": "us"},
                                                             {"descriptor": "India", "id": "in-id", "count": 25}]},
            {"facetParameter": "locations", "values": [{"descriptor": "Noida", "id": "noida-id"}]},
        ]},
    ]

    def handler(request):
        assert request.url.host == "adobe.wd5.myworkdayjobs.com"
        if request.method == "POST":
            assert request.url.path == "/wday/cxs/adobe/external_experienced/jobs"
            body = json.loads(request.content)
            if not body["appliedFacets"]:
                return httpx.Response(200, json={"total": 900, "facets": facets, "jobPostings": []})
            assert body["appliedFacets"] == {"locationCountry": ["in-id"]}
            start = body["offset"]
            jobs = [{"title": f"Software Engineer {start + i}", "externalPath": f"/job/Noida/SWE_{start + i}",
                     "locationsText": "Noida" if i else "2 Locations", "postedOn": "Posted 3 Days Ago",
                     "bulletFields": [f"R{start + i}"]} for i in range(min(20, 25 - start))]
            return httpx.Response(200, json={"total": 25 if start == 0 else 0, "jobPostings": jobs})
        assert request.url.path.startswith("/wday/cxs/adobe/external_experienced/job/Noida/SWE_")
        return httpx.Response(200, json={"jobPostingInfo": {"jobDescription": "<p>Build <b>C++</b> services</p>",
                                                            "location": "Noida", "additionalLocations": ["Bengaluru"],
                                                            "country": {"descriptor": "India"}}})

    calls = _mock(monkeypatch, handler)
    raws = S.fetch_workday("adobe.wd5/external_experienced", "Adobe", TERMS)
    assert len(raws) == 25 and all(r.india_checked and r.company == "Adobe" for r in raws)
    assert raws[0].location is None and raws[1].location == "Noida"  # "2 Locations" is resolved by details
    assert raws[1].url == "https://adobe.wd5.myworkdayjobs.com/external_experienced/job/Noida/SWE_1"
    assert raws[1].posted_at and (datetime.now() - raws[1].posted_at).days in (2, 3) and raws[1].external_id == "R1"
    assert len([c for c in calls if c.method == "POST"]) == 3  # facets + 2 pages
    info = raws[0].details()
    assert info == {"description": "Build C++ services", "location": "Noida; Bengaluru, India"}


def test_smartrecruiters_filters_to_india_and_reads_details(monkeypatch):
    def handler(request):
        if request.url.path.endswith("/postings"):
            assert request.url.params["country"] == "in"
            return httpx.Response(200, json={"totalFound": 1, "content": [
                {"id": "744", "name": "Embedded Software Engineer", "releasedDate": RECENT, "company": {"name": "Bosch Group"},
                 "location": {"city": "Bengaluru", "region": "Karnataka", "country": "in", "remote": False}}]})
        return httpx.Response(200, json={"jobAd": {"sections": {"jobDescription": {"text": "<p>AUTOSAR, C</p>"},
                                                                "qualifications": {"text": "B.E. EI"}}}})

    _mock(monkeypatch, handler)
    [r] = S.fetch_smartrecruiters("BoschGroup", None, TERMS)
    assert (r.title, r.company, r.location) == ("Embedded Software Engineer", "Bosch Group", "Bengaluru, Karnataka, India")
    assert r.url == "https://jobs.smartrecruiters.com/BoschGroup/744" and r.india_checked
    assert r.details()["description"] == "AUTOSAR, C\n\nB.E. EI"


def test_ashby_workable_eightfold_and_amazon(monkeypatch):
    def handler(request):
        host = request.url.host
        if host == "api.ashbyhq.com":
            return httpx.Response(200, json={"jobs": [
                {"id": "a1", "title": "Research Engineer", "location": "New Delhi", "secondaryLocations": [{"location": "Bengaluru"}],
                 "isListed": True, "jobUrl": "https://jobs.ashbyhq.com/openai/a1", "descriptionPlain": "LLMs", "publishedAt": RECENT,
                 "address": {"postalAddress": {"addressCountry": "India"}}},
                {"id": "a2", "title": "Hidden", "isListed": False}]})
        if host == "apply.workable.com":
            return httpx.Response(200, json={"name": "Hugging Face", "jobs": [
                {"title": "ML Engineer", "shortcode": "W1", "shortlink": "https://apply.workable.com/j/W1", "telecommuting": True,
                 "locations": [{"city": "Bengaluru", "region": "Karnataka", "country": "India"}], "description": "<p>Transformers</p>",
                 "published_on": "2026-11-20"}]})
        if host == "apply.careers.microsoft.com":
            assert request.url.params["location"] == "India" and request.url.params["domain"] == "microsoft.com"
            start = int(request.url.params["start"])
            positions = [] if start else [{"id": 197, "displayJobId": "200001", "name": "Software Engineer",
                                           "locations": ["India, Uttar Pradesh, Noida"], "postedTs": NOW.timestamp(),
                                           "positionUrl": "/careers/job/197"}]
            return httpx.Response(200, json={"status": 200, "data": {"positions": positions, "count": 1}})
        if host == "www.amazon.jobs":
            assert request.url.params["normalized_country_code[]"] == "IND"
            return httpx.Response(200, json={"hits": 1, "jobs": [
                {"id_icims": "306", "title": "SDE I", "normalized_location": "Bengaluru, Karnataka, IND", "country_code": "IND",
                 "posted_date": "November 20, 2026", "job_path": "/en/jobs/306/sde-i", "description": "Build<br/>services",
                 "basic_qualifications": "- C++", "business_category": "aws"}]})
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    [a] = S.fetch_ashby("openai", "OpenAI")
    assert a.location == "New Delhi; Bengaluru, India" and a.company == "OpenAI"
    [w] = S.fetch_workable("huggingface")
    assert w.company == "Hugging Face" and w.location == "Bengaluru, Karnataka, India, Remote" and w.description == "Transformers"
    [m] = S.fetch_eightfold("microsoft.com", "Microsoft", TERMS)
    assert m.url == "https://apply.careers.microsoft.com/careers/job/197" and m.external_id == "200001" and m.india_checked
    [z] = S.fetch_amazon(TERMS)
    assert z.company == "Amazon Web Services (AWS)" and z.url == "https://www.amazon.jobs/en/jobs/306/sde-i"
    assert z.posted_at == datetime(2026, 11, 20) and "services" in z.description and z.india_checked


def test_jooble_himalayas_hn_and_rss(monkeypatch, settings):
    settings(jooble_api_key="secret-key", jooble_host="jooble.org")
    monkeypatch.setattr(S.boards, "_jooble_host", None)
    feed = f"""<?xml version="1.0"?><rss version="2.0"><channel>
      <item><title>Backend Engineer at Zerodha</title><link>https://example.org/jobs/1</link>
        <description>&lt;p&gt;Go&lt;/p&gt;</description><pubDate>{NOW.strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>
    </channel></rss>"""

    def handler(request):
        host = request.url.host
        if host == "jooble.org":
            assert request.url.path == "/api/secret-key" and json.loads(request.content)["location"] == "Noida"
            return httpx.Response(200, json={"totalCount": 1, "jobs": [
                {"id": 5, "title": "Data Scientist", "company": "Fractal", "location": "Noida", "snippet": "&nbsp;Python ML",
                 "link": "https://jooble.org/desc/5", "updated": RECENT}]})
        if host == "himalayas.app":
            return httpx.Response(200, json={"jobs": [
                {"title": "ML Engineer", "companyName": "Remote Co", "locationRestrictions": [{"alpha2": "IN", "name": "India"}],
                 "applicationLink": "https://himalayas.app/companies/remote-co/jobs/ml", "guid": "g1", "pubDate": NOW.timestamp(),
                 "description": "<p>Ranking</p>"},
                {"title": "US Only Engineer", "companyName": "Elsewhere", "locationRestrictions": [{"alpha2": "US", "name": "United States"}],
                 "applicationLink": "https://himalayas.app/x", "guid": "g2"}]})
        if host == "hn.algolia.com":
            if request.url.path.endswith("search_by_date"):
                return httpx.Response(200, json={"hits": [{"objectID": "900", "title": "Ask HN: Who is hiring? (November 2026)"}]})
            return httpx.Response(200, json={"hits": [
                {"objectID": "901", "parent_id": 900, "created_at_i": NOW.timestamp(),
                 "comment_text": "Acme AI | ML Engineer | Bengaluru, India | Full-time<p>We train models."},
                {"objectID": "902", "parent_id": 900, "comment_text": "Other Co | Backend Engineer | Remote (US only)"},
                {"objectID": "903", "parent_id": 901, "comment_text": "reply, not a post | Engineer | India"}]})
        if host == "feeds.example.org":
            return httpx.Response(200, content=feed.encode(), headers={"content-type": "application/rss+xml"})
        if host == "dtd.example.org":
            return httpx.Response(200, content=b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>',
                                  headers={"content-type": "application/xml"})
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])
    [j] = S.fetch_jooble(TERMS)
    assert (j.title, j.company, j.location, j.description) == ("Data Scientist", "Fractal", "Noida", "Python ML")
    [h] = S.fetch_himalayas(TERMS)
    assert h.url.startswith("https://himalayas.app/") and h.location == "Remote (India)"
    [n] = S.fetch_hn(TERMS)
    assert (n.company, n.title, n.location) == ("Acme AI", "ML Engineer", "Bengaluru, India")
    [r] = S.fetch_rss("https://feeds.example.org/jobs.rss")
    assert (r.title, r.company, r.description) == ("Backend Engineer", "Zerodha", "Go") and r.source == "rss:feeds.example.org"
    with pytest.raises(S.DiscoveryError, match="document type"):
        S.fetch_rss("https://dtd.example.org/x")


def test_jooble_errors_never_leak_the_key(monkeypatch, settings):
    settings(jooble_api_key="secret-key")
    monkeypatch.setattr(S.boards, "_jooble_host", None)
    _mock(monkeypatch, lambda request: httpx.Response(403))
    with pytest.raises(S.DiscoveryError) as e:
        S.fetch_jooble(TERMS)
    assert "secret-key" not in str(e.value) and "JOOBLE_API_KEY" in str(e.value)


def test_jooble_finds_the_country_host_for_the_key(monkeypatch, settings):
    settings(jooble_api_key="k", jooble_host="jooble.org")
    monkeypatch.setattr(S.boards, "_jooble_host", None)
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        if request.url.host != "in.jooble.org":
            return httpx.Response(403)
        return httpx.Response(200, json={"jobs": [{"id": 1, "title": "SDE", "company": "X", "location": "Noida", "link": "https://j/1"}]})

    _mock(monkeypatch, handler)
    assert len(S.fetch_jooble(TERMS)) == 1 and S.boards._jooble_host == "in.jooble.org"
    assert hosts == ["jooble.org", "in.jooble.org"]  # one search term × one place; the working host is remembered


def test_catalog_companies_and_auto_detection(client, monkeypatch, settings):
    from app.services import catalog

    settings(adzuna_app_id=None, adzuna_app_key=None)
    lever_calls = []

    def handler(request):
        url = str(request.url)
        if url.startswith("https://api.lever.co/v0/postings/razorpay"):
            lever_calls.append(url)
            return httpx.Response(200, json=[{"id": "R1", "text": "Software Engineer", "hostedUrl": "https://jobs.lever.co/razorpay/R1",
                                              "categories": {"location": "Bengaluru"}, "country": "IN", "createdAt": RECENT_MS}])
        if url.startswith("https://boards-api.greenhouse.io/v1/boards/databricks/jobs"):
            return httpx.Response(200, json={"jobs": [
                {"id": 7, "title": "Software Engineer - New Grad", "absolute_url": "https://databricks.com/7",
                 "location": {"name": "Bengaluru, India"}, "updated_at": RECENT, "content": "Spark"}]})
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    assert "auto:razorpay" in catalog.BY_ID["razorpay"].sources
    h = register(client)
    _prefs(client, h, greenhouse_boards=[], lever_sites=[], companies=["razorpay", "databricks", "apple", "nope"])
    r = _refresh(client, h)
    assert r["added"] == 2, r
    jobs = {j["company"]: j for j in client.get("/api/jobs", headers=h).json()["items"]}
    assert jobs["Razorpay"]["source"] == "lever:razorpay" and jobs["Databricks"]["source_label"] == "Greenhouse"
    detected = len(lever_calls)
    src = client.get("/api/jobs/sources", headers=h).json()
    razor = next(c for c in src["companies"] if c["id"] == "razorpay")
    assert razor["selected"] and razor["sources"][0]["resolved"] == "lever:razorpay" and razor["sources"][0]["platform"] == "Lever"
    apple = next(c for c in src["companies"] if c["id"] == "apple")
    assert apple["selected"] and not apple["automatic"] and apple["portal"].startswith("https://jobs.apple.com/")
    assert {g["id"] for g in src["groups"]} >= {"big_tech", "semis", "quant"} and any(a["id"] == "internshala" for a in src["alerts"])
    from app.ratelimit import limiter
    limiter.reset()
    _refresh(client, h)
    assert len(lever_calls) == detected + 1  # the board found last time is reused: no second detection


def test_check_source_endpoint(client, boards):
    h = register(client)
    r = client.post("/api/jobs/sources/check", json={"source": "https://jobs.lever.co/beta"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["token"] == "lever:beta" and body["fetched"] == 1 and body["in_india"] == 1 and body["platform"] == "Lever"
    bad = client.post("/api/jobs/sources/check", json={"source": "https://www.linkedin.com/jobs/view/1"}, headers=h)
    assert bad.status_code == 422 and "alert" in bad.json()["detail"]


def test_auto_source_follows_a_company_that_moved(monkeypatch):
    from app.services.fetching import DETECT_VERSION, PlannedSource, fetch_one

    state = {"moved": False}

    def handler(request):
        url = str(request.url)
        if url.startswith("https://api.lever.co/v0/postings/razorpay") and not state["moved"]:
            return httpx.Response(200, json=[{"id": "R1", "text": "SDE", "hostedUrl": "https://jobs.lever.co/razorpay/R1",
                                              "categories": {"location": "Bengaluru"}, "country": "IN"}])
        if url.startswith("https://api.ashbyhq.com/posting-api/job-board/razorpay") and state["moved"]:
            return httpx.Response(200, json={"jobs": [{"id": "a1", "title": "SDE", "location": "Bengaluru",
                                                       "jobUrl": "https://jobs.ashbyhq.com/razorpay/a1"}]})
        return httpx.Response(404)

    calls = _mock(monkeypatch, handler)
    src = PlannedSource("auto:razorpay", "Razorpay", "razorpay", "Razorpay")
    res, raws = fetch_one(src, TERMS, {})
    assert res.ok and res.resolved == "lever:razorpay" and len(raws) == 1
    resolved = {"auto:razorpay": {"to": res.resolved, "at": "2026-11-01T00:00:00", "v": DETECT_VERSION}}
    before = len(calls)
    res, raws = fetch_one(src, TERMS, resolved)
    assert res.ok and res.resolved is None and len(calls) == before + 1  # the board found last time, no lookup
    state["moved"] = True
    res, raws = fetch_one(src, TERMS, resolved)
    assert res.ok and res.resolved == "ashby:razorpay" and raws[0].url == "https://jobs.ashbyhq.com/razorpay/a1"


def test_qualcomm_uses_its_own_eightfold_site():
    """Checked live on 2026-11-23: careers.qualcomm.com serves the same job API as Microsoft's careers site."""
    assert S.eightfold_host("qualcomm.com") == "careers.qualcomm.com"
    assert S.parse_source("eightfold:qualcomm.com") == "eightfold:qualcomm.com"
    assert S.careers_page("eightfold:qualcomm.com") == "https://careers.qualcomm.com/careers?domain=qualcomm.com"


def test_detection_needs_a_board_that_lists_something(monkeypatch):
    """Workable answers any account name with an empty list; an empty board elsewhere is usually one a company
    left behind. Neither counts as found."""
    from datetime import timedelta

    from app.models import utcnow
    from app.services.fetching import DETECT_VERSION, PlannedSource, fetch_one

    def handler(request):
        url = str(request.url)
        if request.url.host == "apply.workable.com":
            if "/accounts/acme-analytics" in url:
                return httpx.Response(200, json={"name": "Acme", "jobs": [{"title": "Data Scientist", "shortcode": "AB12",
                                                                             "url": "https://apply.workable.com/j/AB12", "country": "India", "city": "Noida"}]})
            return httpx.Response(200, json={"name": "", "jobs": []})
        if url.startswith("https://api.lever.co/v0/postings/acme"):
            return httpx.Response(200, json=[])  # an old, empty board
        return httpx.Response(404)

    _mock(monkeypatch, handler)
    assert S.detect("acme") is None
    assert S.detect("acme-analytics") == "workable:acme-analytics"

    src = PlannedSource("auto:acme", "Acme", "acme", "Acme")
    stale = {"auto:acme": {"to": "workable:acme", "at": utcnow().isoformat()}}  # saved by the older lookup
    res, raws = fetch_one(src, TERMS, stale)
    assert res.skipped == "no_feed" and res.resolved == "" and raws == []

    week_old = (utcnow() - timedelta(days=8)).isoformat()
    empty = {"auto:acme": {"to": "lever:acme", "at": week_old, "v": DETECT_VERSION}}
    res, raws = fetch_one(src, TERMS, empty)  # listed nothing for a week: looked up again
    assert res.skipped == "no_feed" and res.resolved == ""
