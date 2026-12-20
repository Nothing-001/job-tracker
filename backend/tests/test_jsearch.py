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
def fresh_budget(monkeypatch, tmp_path):
    monkeypatch.setattr(S.boards, "_usage_path", lambda: tmp_path / "jsearch-usage.json")
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])


def test_no_key_means_no_requests(monkeypatch, settings):
    settings(jsearch_api_key=None)
    calls = _mock(monkeypatch, lambda r: httpx.Response(500))
    assert S.fetch_jsearch(TERMS) == [] and calls == []


def test_reads_jobs_sends_the_key_as_a_header_and_makes_one_search(monkeypatch, settings):
    settings(jsearch_api_key="secret-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": [JOB, {**JOB, "job_id": "us", "job_country": "US"}], "cursor": None}})

    _mock(monkeypatch, handler)
    out = S.fetch_jsearch(TERMS)
    assert len(seen) == 1  # one search a check; the role changes from one check to the next
    assert all(r.headers["x-api-key"] == "secret-key" and "secret-key" not in str(r.url) for r in seen)
    assert seen[0].url.path == "/jsearch/search-v2" and seen[0].url.params["query"] == "data engineer in Noida"
    assert seen[0].url.params["country"] == "in" and seen[0].url.params["date_posted"] == "week"
    j, other = out[0], out[1]
    assert (j.source, j.title, j.company, j.url, j.description, j.location) == (
        "jsearch", "ML Engineer", "Fractal", "https://careers.fractal.ai/jobs/1", "Python", "Noida, Uttar Pradesh")
    assert j.india_checked and (j.pay.min, j.pay.max, j.pay.currency, j.pay.period) == (1_500_000, 2_400_000, "INR", "year")
    assert not other.india_checked and other.pay is None  # no currency in the feed: only India's figures are read as rupees


def test_checks_rotate_through_the_roles_and_make_at_most_three_searches_a_day(monkeypatch, settings):
    settings(jsearch_api_key="k")
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"status": "OK", "data": {"jobs": []}}))
    for _ in range(5):
        S.fetch_jsearch(TERMS)
    assert [c.url.params["query"] for c in calls] == ["data engineer in Noida", "backend engineer in Noida", "ml engineer in Noida"]


def test_the_plan_is_counted_by_the_month_and_kept_over_a_restart(monkeypatch, settings, tmp_path):
    import json
    from datetime import UTC, datetime

    settings(jsearch_api_key="k")
    month = datetime.now(UTC).strftime("%Y-%m")
    usage = tmp_path / "jsearch-usage.json"
    usage.write_text(json.dumps({"month": month, "used": 130}))
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"data": {"jobs": []}}))
    S.fetch_jsearch(TERMS)  # automatic checks stop at 130 so the button keeps its searches
    assert calls == []
    usage.write_text(json.dumps({"month": month, "used": 190}))
    assert S.boards._spend_jsearch(automatic=False) is None  # all 190 used
    usage.write_text(json.dumps({"month": "2020-01", "used": 190}))  # an old month starts again
    assert S.boards._spend_jsearch(automatic=False) == 1
    assert json.loads(usage.read_text())["used"] == 1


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


def test_every_second_search_looks_for_a_company_the_app_cannot_read(monkeypatch, settings):
    settings(jsearch_api_key="k")
    terms = S.SearchTerms(queries=["ml engineer"], places=["Noida"], india=True, remote_ok=True, sweep=["Zoho", "Flipkart"])
    seen = []

    def handler(request):
        seen.append(request.url.params["query"])
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": [
            {**JOB, "job_id": "z", "employer_name": "Zoho Corporation"}, {**JOB, "job_id": "o", "employer_name": "Somebody Else"}]}})

    _mock(monkeypatch, handler)
    first = S.fetch_jsearch(terms)
    second = S.fetch_jsearch(terms)  # a company search keeps only that company's jobs
    third = S.fetch_jsearch(terms)
    assert seen == ["ml engineer in Noida", "ml engineer at Zoho in India", "ml engineer in Noida"]
    assert len(first) == 2 and [j.company for j in second] == ["Zoho Corporation"] and len(third) == 2
