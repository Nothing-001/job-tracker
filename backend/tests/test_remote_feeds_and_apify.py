"""Remote-job feeds (Remote OK, Jobicy, Arbeitnow, We Work Remotely) and the optional Apify careers-site source."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.services import sources as S
from app.services.sources import apify

from .test_discovery import TERMS, _mock


def test_remoteok_skips_its_terms_row_and_jobs_not_open_to_india(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, json=[
        {"legal": "API Terms of Service: link back..."},
        {"id": "1", "position": "Backend Engineer", "company": "Acme", "location": "Asia", "epoch": 1797679207,
         "url": "https://remoteOK.com/remote-jobs/1", "salary_min": 40000, "salary_max": 60000, "description": "<p>Go</p>"},
        {"id": "2", "position": "Backend Engineer", "company": "Beta", "location": "United States"},
        {"id": "3", "position": "Account Executive", "company": "Gamma", "location": "Worldwide"},
        {"id": "4", "position": "Data Scientist", "company": "Delta", "location": "India"},
    ]))
    raws = S.fetch_remoteok(TERMS)
    assert [r.company for r in raws] == ["Acme", "Delta"]
    acme, delta = raws
    assert acme.location == "Remote (Asia)" and acme.pay.min == 40000 and not acme.india_checked
    assert delta.india_checked and acme.url.startswith("https://remoteOK.com/")


def test_jobicy_asks_for_jobs_open_to_india(monkeypatch):
    def handler(request):
        assert request.url.params["geo"] == "india"
        return httpx.Response(200, json={"jobs": [
            {"id": 9, "jobTitle": "ML Engineer", "companyName": "Acme", "jobGeo": "APAC", "url": "https://jobicy.com/jobs/9",
             "pubDate": "2026-12-20T02:48:59+00:00", "salaryMin": 30000, "salaryMax": 50000, "salaryCurrency": "USD",
             "salaryPeriod": "yearly", "jobDescription": "<p>PyTorch</p>"},
            {"id": 10, "jobTitle": "Onboarding Expert", "companyName": "Beta", "jobGeo": "APAC"},
        ]})

    _mock(monkeypatch, handler)
    [r] = S.fetch_jobicy(TERMS)
    assert (r.title, r.location, r.india_checked) == ("ML Engineer", "Remote (APAC)", True)
    assert r.pay.period == "year" and "PyTorch" in r.description


def test_arbeitnow_keeps_only_remote_tech_jobs_open_to_india(monkeypatch):
    def handler(request):
        return httpx.Response(200, json={"data": [
            {"slug": "a", "title": "Software Engineer", "company_name": "Acme", "remote": True, "location": "Worldwide",
             "url": "https://www.arbeitnow.com/jobs/a", "created_at": 1797760519},
            {"slug": "b", "title": "Software Engineer", "company_name": "Beta", "remote": False, "location": "Hamburg"},
            {"slug": "c", "title": "Software Engineer", "company_name": "Gamma", "remote": True, "location": "Berlin"},
        ], "links": {"next": None}})

    _mock(monkeypatch, handler)
    [r] = S.fetch_arbeitnow(TERMS)  # Gamma is remote within Germany: not open to someone in India
    assert r.company == "Acme" and r.location == "Remote (Worldwide)"


WWR = b"""<?xml version="1.0"?><rss version="2.0"><channel>
<item><title>Acme: Senior Backend Engineer</title><region>Anywhere in the World</region>
<pubDate>Sat, 21 Nov 2026 18:31:16 +0000</pubDate><guid>https://weworkremotely.com/remote-jobs/acme-1</guid>
<link>https://weworkremotely.com/remote-jobs/acme-1</link><description>&lt;p&gt;Rust&lt;/p&gt;</description></item>
<item><title>Beta: Platform Engineer</title><region>USA Only</region><link>https://weworkremotely.com/x</link></item>
</channel></rss>"""


def test_we_work_remotely_feed(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(200, content=WWR))
    [r] = S.fetch_wwr(TERMS)
    assert (r.company, r.title, r.location) == ("Acme", "Senior Backend Engineer", "Remote (Anywhere in the World)")


# ------------------------------------------------------------------ Apify
@pytest.fixture()
def usage(monkeypatch, tmp_path):
    path = tmp_path / "apify-usage.json"
    monkeypatch.setattr(apify, "_usage_path", lambda: path)
    return path


ITEM = {"id": 123, "title": "Embedded Software Engineer", "organization": "Acme", "url": "https://acme.wd1.myworkdayjobs.com/x",
        "locations_normalized": ["Noida, Uttar Pradesh, India"], "date_posted": "2026-12-19T10:00:00",
        "description_text": "C, RTOS", "source": "workday"}


def test_apify_needs_a_token(settings, usage):
    settings(apify_token=None)
    with pytest.raises(S.DiscoveryError, match="APIFY_TOKEN"):
        S.fetch_apify(TERMS)


def test_apify_run_asks_for_india_and_counts_the_jobs(monkeypatch, settings, usage):
    settings(apify_token="tok", apify_monthly_jobs=1000)
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201, json=[ITEM])

    _mock(monkeypatch, handler)
    [r] = S.fetch_apify(TERMS)
    req = seen[0]
    body = json.loads(req.content)
    assert req.method == "POST" and req.url.path.endswith("/acts/fantastic-jobs~career-site-job-listing-api/run-sync-get-dataset-items")
    assert req.headers["Authorization"] == "Bearer tok" and "tok" not in str(req.url)
    assert body["locationSearch"] == ["India"] and body["titleSearch"] == TERMS.queries and body["timeRange"] == "7d"
    assert 10 <= body["limit"] <= 200  # this month's 1,000 shared over the days left
    assert (r.source, r.company, r.location, r.india_checked) == ("apify", "Acme", "Noida, Uttar Pradesh, India", True)
    assert json.loads(usage.read_text())["jobs"] == 1
    assert S.fetch_apify(TERMS) == [] and len(seen) == 1  # once a day


def test_apify_stops_at_the_monthly_cap(settings, usage):
    settings(apify_token="tok", apify_monthly_jobs=1000)
    usage.write_text(json.dumps({"month": datetime.now(UTC).strftime("%Y-%m"), "jobs": 995}))
    with pytest.raises(S.DiscoveryError, match="used up"):
        S.fetch_apify(TERMS)
    assert apify.jobs_left() == 5


def test_apify_rejected_token(monkeypatch, settings, usage):
    settings(apify_token="bad")
    _mock(monkeypatch, lambda r: httpx.Response(401))
    with pytest.raises(S.DiscoveryError, match="rejected the token"):
        S.fetch_apify(TERMS)
    assert not usage.exists()  # nothing counted


def test_apify_spreads_the_monthly_jobs_over_the_month(monkeypatch, settings):
    settings(apify_monthly_jobs=350)

    class Day(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 1, tzinfo=UTC)

    monkeypatch.setattr(apify, "datetime", Day)
    assert apify._run_limit(350) == 12  # 350 over 31 days
    assert apify._run_limit(5) == 5
    Day.now = classmethod(lambda cls, tz=None: datetime(2026, 12, 31, tzinfo=UTC))  # type: ignore[method-assign]
    assert apify._run_limit(150) == 150  # the last day takes what's left


def test_india_means_india_not_indiana():
    from app.services.sources.remote_boards import open_to_india

    assert open_to_india("India") and open_to_india("Worldwide") and open_to_india("")
    assert not open_to_india("Indiana, USA") and not open_to_india("Indianapolis")


def test_apify_counts_a_charged_run_it_could_not_read(monkeypatch, settings, usage):
    settings(apify_token="tok", apify_monthly_jobs=350)
    _mock(monkeypatch, lambda r: httpx.Response(201, content=b"not json"))
    with pytest.raises(S.DiscoveryError):
        S.fetch_apify(TERMS)
    assert json.loads(usage.read_text())["jobs"] >= 10
