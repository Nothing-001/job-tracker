"""SerpApi (Google Jobs, free plan): off without a key, India jobs only, a monthly cap, no key in errors."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.services import sources as S
from app.services.fetching import plan_sources
from app.user_settings import Preferences

from .test_discovery import _mock

TERMS = S.SearchTerms(queries=["ml engineer"], places=[], india=True, remote_ok=True,
                      google=["ml engineer in Noida", "data engineer in Noida", "backend engineer in Noida"])

JOB = {
    "title": "ML Engineer", "company_name": "Fractal", "location": "Noida, Uttar Pradesh, India", "via": "via LinkedIn",
    "share_link": "https://www.google.com/search?q=x", "description": "<p>Python</p>", "job_id": "abc==",
    "detected_extensions": {"posted_at": "4 days ago", "salary": "₹15–24 LPA", "schedule_type": "Full-time"},
    "apply_options": [{"title": "Fractal careers", "link": "https://careers.fractal.ai/jobs/1"}],
}


@pytest.fixture(autouse=True)
def one_search_a_check(monkeypatch, settings, tmp_path):
    """How many a check makes is in test_google_searches.py."""
    settings(data_dir=str(tmp_path))  # an unused month
    monkeypatch.setattr(S.plans.Plan, "searches", lambda plan: iter([n] if (n := plan.spend()) else []))
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])


def test_no_key_means_no_requests(monkeypatch, settings):
    settings(serpapi_api_key=None)
    calls = _mock(monkeypatch, lambda r: httpx.Response(500))
    assert S.fetch_serpapi(TERMS) == [] and calls == []


def test_reads_india_jobs_from_one_search_and_uses_the_employers_own_link(monkeypatch, settings):
    settings(serpapi_api_key="secret-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"jobs_results": [JOB, {**JOB, "job_id": "us", "location": "Austin, TX"}]})

    _mock(monkeypatch, handler)
    out = S.fetch_serpapi(TERMS)
    assert len(seen) == 1 and seen[0].url.path == "/search"
    q = seen[0].url.params
    assert (q["engine"], q["gl"], q["q"]) == ("google_jobs", "in", "ml engineer in Noida")
    assert [(j.source, j.title, j.company, j.url, j.description) for j in out] == [
        ("serpapi", "ML Engineer", "Fractal", "https://careers.fractal.ai/jobs/1", "Python")]
    assert out[0].posted_at and 3 <= (datetime.now(UTC).replace(tzinfo=None) - out[0].posted_at).days <= 4
    assert out[0].pay and out[0].pay.currency == "INR"


def test_a_job_with_no_apply_link_uses_the_share_link(monkeypatch, settings):
    settings(serpapi_api_key="k")
    bare = {**JOB, "apply_options": []}
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"jobs_results": [bare]}))
    out = S.fetch_serpapi(TERMS)
    assert [j.url for j in out] == ["https://www.google.com/search?q=x"]


LINKEDIN, SHINE, BLOG = "https://in.linkedin.com/jobs/view/1", "https://www.shine.com/jobs/1", "https://jobsforfreshers.example/fractal-ml-engineer"
OWN, OTHERS = "https://careers.fractal.ai/jobs/1", "https://jobsforfreshers.example/globex-ml-engineer"


@pytest.mark.parametrize(("offered", "kept"), [
    ([LINKEDIN, SHINE, BLOG, OWN], OWN),  # the company's own page, wherever Google puts it
    ([SHINE, "https://boards.greenhouse.io/fractal/jobs/7"], "https://boards.greenhouse.io/fractal/jobs/7"),
    ([LINKEDIN, SHINE, BLOG], BLOG),  # one that names the company and may be read: the way there can be found on it
    ([SHINE, OTHERS], SHINE),  # Google can mix in another company's job of the same title
    ([LINKEDIN, SHINE], SHINE),
    ([LINKEDIN], LINKEDIN),  # with nothing else it's still kept, for you to open
])
def test_the_best_of_the_places_to_apply_is_kept(monkeypatch, settings, offered, kept):
    settings(serpapi_api_key="k")
    options = [{"title": "Somewhere", "link": link} for link in offered]
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"jobs_results": [{**JOB, "company_name": "Fractal", "apply_options": options}]}))
    assert [j.url for j in S.fetch_serpapi(TERMS)] == [kept]


def test_checks_go_through_the_searches_in_turn(monkeypatch, settings):
    settings(serpapi_api_key="k")
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"jobs_results": []}))
    for _ in range(4):
        S.fetch_serpapi(TERMS)
    assert [c.url.params["q"] for c in calls] == [*TERMS.google, TERMS.google[0]]


def test_the_plan_is_counted_by_the_month_and_kept_over_a_restart(monkeypatch, settings, tmp_path):
    settings(serpapi_api_key="k")
    month = datetime.now(UTC).strftime("%Y-%m")
    usage = tmp_path / "serpapi-usage.json"
    usage.write_text(json.dumps({"month": month, "used": 240}))
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"jobs_results": []}))
    assert S.fetch_serpapi(TERMS) == [] and calls == []  # all 240 used
    usage.write_text(json.dumps({"month": "2020-01", "used": 240}))  # an old month starts again
    S.fetch_serpapi(TERMS)
    assert len(calls) == 1 and json.loads(usage.read_text())["used"] == 1


def test_an_empty_google_answer_is_not_a_failure(monkeypatch, settings):
    settings(serpapi_api_key="k")
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"error": "Google hasn't returned any results for this query."}))
    assert S.fetch_serpapi(TERMS) == []


@pytest.mark.parametrize("status, text", [(401, "rejected the API key"), (403, "rejected the API key"), (429, "plan limit")])
def test_errors_say_what_happened_and_never_carry_the_key(monkeypatch, settings, status, text):
    settings(serpapi_api_key="secret-key")
    _mock(monkeypatch, lambda r: httpx.Response(status, json={"error": "Invalid API key. secret-key"}))
    with pytest.raises(S.DiscoveryError) as e:
        S.fetch_serpapi(TERMS)
    assert text in str(e.value) and "secret-key" not in str(e.value)


def test_another_error_message_is_shown_without_the_key(monkeypatch, settings):
    settings(serpapi_api_key="secret-key")
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"error": "Something broke."}))
    with pytest.raises(S.DiscoveryError, match="Something broke"):
        S.fetch_serpapi(TERMS)


def test_it_is_planned_only_with_a_key_and_when_switched_on(settings):
    settings(serpapi_api_key=None)
    assert "serpapi" not in [p.token for p in plan_sources(Preferences())]
    settings(serpapi_api_key="k")
    assert "serpapi" in [p.token for p in plan_sources(Preferences())]
    assert "serpapi" not in [p.token for p in plan_sources(Preferences(use_serpapi=False))]
