"""JSearch (Google for Jobs via OpenWeb Ninja): off without a key, India-only pay, a monthly cap, no key in errors."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.services import sources as S
from app.services.fetching import plan_sources
from app.user_settings import Preferences

from .test_discovery import RECENT, _mock

TERMS = S.SearchTerms(queries=["ml engineer"], places=[], india=True, remote_ok=True,
                      google=["ml engineer in Noida", "data engineer in Noida", "backend engineer in Noida"])

JOB = {
    "job_id": "abc==", "job_title": "ML Engineer", "employer_name": "Fractal", "job_publisher": "LinkedIn",
    "job_apply_link": "https://careers.fractal.ai/jobs/1", "job_description": "<p>Python</p>", "job_location": "Noida, Uttar Pradesh",
    "job_country": "IN", "job_posted_at_datetime_utc": RECENT, "job_min_salary": 1_500_000, "job_max_salary": 2_400_000,
    "job_salary_period": "YEAR",
}


@pytest.fixture(autouse=True)
def one_search_a_check(monkeypatch, settings, tmp_path):
    """How many a check makes is in test_google_searches.py."""
    settings(data_dir=str(tmp_path))  # an unused month
    monkeypatch.setattr(S.plans.Plan, "searches", lambda plan: iter([n] if (n := plan.spend()) else []))
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])


def test_no_key_means_no_requests(monkeypatch, settings):
    settings(jsearch_api_key=None)
    calls = _mock(monkeypatch, lambda r: httpx.Response(500))
    assert S.fetch_jsearch(TERMS) == [] and calls == []


def test_reads_jobs_and_sends_the_key_as_a_header(monkeypatch, settings):
    settings(jsearch_api_key="secret-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": [JOB, {**JOB, "job_location": "Austin, TX", "job_country": "US"}], "cursor": None}})

    _mock(monkeypatch, handler)
    out = S.fetch_jsearch(TERMS)
    assert len(seen) == 1 and seen[0].headers["x-api-key"] == "secret-key" and "secret-key" not in str(seen[0].url)
    assert seen[0].url.path == "/jsearch/search-v2" and seen[0].url.params["query"] == "backend engineer in Noida"
    assert seen[0].url.params["country"] == "in" and seen[0].url.params["date_posted"] == "month"
    j, other = out[0], out[1]
    assert (j.source, j.title, j.company, j.url, j.description, j.location) == (
        "jsearch", "ML Engineer", "Fractal", "https://careers.fractal.ai/jobs/1", "Python", "Noida, Uttar Pradesh")
    assert j.india_checked and (j.pay.min, j.pay.max, j.pay.currency, j.pay.period) == (1_500_000, 2_400_000, "INR", "year")
    assert not other.india_checked and other.pay is None  # no currency in the feed: only India's figures are read as rupees


def test_the_companys_own_page_is_kept_when_it_is_among_the_places_to_apply(monkeypatch, settings):
    settings(jsearch_api_key="k")
    job = {**JOB, "job_apply_link": "https://www.shine.com/jobs/1", "apply_options": [
        {"publisher": "Shine", "apply_link": "https://www.shine.com/jobs/1"}, {"publisher": "Fractal", "apply_link": "https://careers.fractal.ai/jobs/9"}]}
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"data": {"jobs": [job]}}))
    assert [j.url for j in S.fetch_jsearch(TERMS)] == ["https://careers.fractal.ai/jobs/9"]


def test_checks_go_through_the_searches_from_the_last(monkeypatch, settings):
    settings(jsearch_api_key="k")
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"status": "OK", "data": {"jobs": []}}))
    for _ in range(4):
        S.fetch_jsearch(TERMS)
    assert [c.url.params["query"] for c in calls] == [
        "backend engineer in Noida", "data engineer in Noida", "ml engineer in Noida", "backend engineer in Noida"]


def test_the_plan_is_counted_by_the_month_and_kept_over_a_restart(monkeypatch, settings, tmp_path):
    settings(jsearch_api_key="k")
    month = datetime.now(UTC).strftime("%Y-%m")
    usage = tmp_path / "jsearch-usage.json"
    usage.write_text(json.dumps({"month": month, "used": 130}))
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"data": {"jobs": []}}))
    S.fetch_jsearch(TERMS)  # automatic checks stop at 130 so the button keeps its searches
    assert calls == []
    usage.write_text(json.dumps({"month": month, "used": 190}))
    assert S.plans.JSEARCH.spend(automatic=False) is None  # all 190 used
    usage.write_text(json.dumps({"month": "2020-01", "used": 190}))  # an old month starts again
    assert S.plans.JSEARCH.spend(automatic=False) == 1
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
    settings(jsearch_api_key=None)
    assert "jsearch" not in [p.token for p in plan_sources(Preferences())]
    settings(jsearch_api_key="k")
    assert "jsearch" in [p.token for p in plan_sources(Preferences())]
    assert "jsearch" not in [p.token for p in plan_sources(Preferences(use_jsearch=False))]


def test_every_second_search_looks_for_a_company_the_app_cannot_read(monkeypatch, settings):
    settings(jsearch_api_key="k")
    terms = S.SearchTerms(queries=["ml engineer"], places=[], india=True, remote_ok=True, google=["ml engineer in Noida"],
                          sweep=["Zoho", "Flipkart"])
    seen = []

    def handler(request):
        seen.append(request.url.params["query"])
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": [  # a name inside another word is another company's
            {**JOB, "employer_name": "Zoho Corporation"}, {**JOB, "employer_name": "Bezohol"}]}})

    _mock(monkeypatch, handler)
    first = S.fetch_jsearch(terms)
    second = S.fetch_jsearch(terms)  # a company search keeps only that company's jobs
    third = S.fetch_jsearch(terms)
    assert seen == ["ml engineer in Noida", "ml engineer at Zoho in India", "ml engineer in Noida"]
    assert len(first) == 2 and [j.company for j in second] == ["Zoho Corporation"] and len(third) == 2
