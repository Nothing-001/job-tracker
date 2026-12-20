"""JSearch (Google for Jobs via OpenWeb Ninja): off without a key, India-only pay, a daily cap, no key in errors."""

import httpx
import pytest

from app.services import sources as S
from app.services.fetching import plan_sources

from .test_discovery import RECENT, _mock

TERMS = S.SearchTerms(queries=["ml engineer", "data engineer", "backend engineer", "extra role"], places=["Noida", "Pune"], india=True, remote_ok=True)

JOB = {
    "job_id": "abc==", "job_title": "ML Engineer", "employer_name": "Fractal", "job_publisher": "LinkedIn",
    "job_apply_link": "https://careers.fractal.ai/jobs/1", "job_description": "<p>Python</p>", "job_location": "Noida, Uttar Pradesh",
    "job_country": "IN", "job_posted_at_datetime_utc": RECENT, "job_min_salary": 1_500_000, "job_max_salary": 2_400_000,
    "job_salary_period": "YEAR",
}


@pytest.fixture(autouse=True)
def fresh_budget(monkeypatch):
    monkeypatch.setattr(S.boards, "_jsearch_day", ("", 0))
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])


def test_no_key_means_no_requests(monkeypatch, settings):
    settings(jsearch_api_key=None)
    calls = _mock(monkeypatch, lambda r: httpx.Response(500))
    assert S.fetch_jsearch(TERMS) == [] and calls == []


def test_reads_jobs_sends_the_key_as_a_header_and_makes_three_calls(monkeypatch, settings):
    settings(jsearch_api_key="secret-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": [JOB, {**JOB, "job_id": "us", "job_country": "US"}], "cursor": None}})

    _mock(monkeypatch, handler)
    out = S.fetch_jsearch(TERMS)
    assert len(seen) == 3  # one per role, at most three
    assert all(r.headers["x-api-key"] == "secret-key" and "secret-key" not in str(r.url) for r in seen)
    assert seen[0].url.path == "/jsearch/search-v2" and seen[0].url.params["query"] == "ml engineer in Noida"
    assert seen[0].url.params["country"] == "in" and seen[0].url.params["date_posted"] == "week"
    j, other = out[0], out[1]
    assert (j.source, j.title, j.company, j.url, j.description, j.location) == (
        "jsearch", "ML Engineer", "Fractal", "https://careers.fractal.ai/jobs/1", "Python", "Noida, Uttar Pradesh")
    assert j.india_checked and (j.pay.min, j.pay.max, j.pay.currency, j.pay.period) == (1_500_000, 2_400_000, "INR", "year")
    assert not other.india_checked and other.pay is None  # no currency in the feed: only India's figures are read as rupees


def test_a_daily_cap_protects_the_small_free_plan(monkeypatch, settings):
    settings(jsearch_api_key="k")
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"status": "OK", "data": {"jobs": []}}))
    for _ in range(5):
        S.fetch_jsearch(TERMS)
    assert len(calls) == 9


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_key_is_reported_without_the_key(monkeypatch, settings, status):
    settings(jsearch_api_key="secret-key")
    _mock(monkeypatch, lambda r: httpx.Response(status, json={"message": "secret-key is wrong"}))
    with pytest.raises(S.DiscoveryError) as e:
        S.fetch_jsearch(TERMS)
    assert "secret-key" not in str(e.value) and "JSEARCH_API_KEY" in str(e.value)


def test_an_used_up_plan_is_a_retry_later_not_a_failure_of_the_key(monkeypatch, settings):
    settings(jsearch_api_key="k")
    _mock(monkeypatch, lambda r: httpx.Response(429))
    with pytest.raises(S.DiscoveryError, match="plan limit"):
        S.fetch_jsearch(TERMS)


def test_the_source_is_planned_only_with_a_key_and_the_switch_on(settings):
    from app.user_settings import Preferences

    settings(jsearch_api_key=None)
    assert "jsearch" not in [p.token for p in plan_sources(Preferences())]
    settings(jsearch_api_key="k")
    assert "jsearch" in [p.token for p in plan_sources(Preferences())]
    assert "jsearch" not in [p.token for p in plan_sources(Preferences(use_jsearch=False))]
