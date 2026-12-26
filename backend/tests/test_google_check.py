"""Check on Google: finds the same job in Google for Jobs' answer, says where from, and never changes the job."""

import json
from datetime import UTC, datetime

import httpx
import pytest

from app.models import User
from app.services import sources as S
from app.services.google_match import same_job_hits

from .conftest import register
from .test_closing import GH, GH_URL, _posting
from .test_discovery import _mock


def job(title="Senior ML Engineer", company="Acme", **kw):
    return {"job_title": title, "employer_name": company, "job_publisher": "LinkedIn", "job_apply_link": "https://x.example/1",
            "job_apply_is_direct": False, "job_location": "Noida", "job_posted_at": "2 days ago", **kw}


def test_the_same_job_is_matched_by_company_and_title_not_by_a_loose_word():
    jobs = [job("Senior ML Engineer, Noida"), job("Engineer"), job("Senior ML Engineer", "Other Corp"),
            job("Senior ML Engineer", "Acme Inc.", job_publisher="Acme Careers", job_apply_is_direct=True)]
    hits = same_job_hits("Senior ML Engineer", "Acme Pvt Ltd", jobs)
    assert [h["publisher"] for h in hits] == ["Acme Careers", "LinkedIn"]  # the employer's own link first
    assert same_job_hits("Engineer", "Acme", [job("Software Engineer, Backend Platform Team")]) == []


@pytest.fixture(autouse=True)
def fresh_budget(monkeypatch, settings, tmp_path):
    settings(data_dir=str(tmp_path))  # an unused month
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])


def _ask(client, session_factory):
    h = register(client)
    with session_factory() as db:
        pid = _posting(db, db.query(User).one(), GH, GH_URL.format(1), title="Senior ML Engineer", company="Acme").id
    return h, pid


def test_without_a_key_it_says_so_and_asks_nothing(client, session_factory, monkeypatch, settings):
    settings(jsearch_api_key=None)
    calls = _mock(monkeypatch, lambda r: httpx.Response(500))
    h, pid = _ask(client, session_factory)
    r = client.post(f"/api/jobs/{pid}/google-check", headers=h)
    assert r.status_code == 502 and "JSEARCH_API_KEY" in r.json()["detail"] and calls == []


def test_it_reports_where_the_job_is_listed_and_leaves_the_job_alone(client, session_factory, monkeypatch, settings):
    settings(jsearch_api_key="secret-key")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"status": "OK", "data": {"jobs": [job()]}})

    _mock(monkeypatch, handler)
    h, pid = _ask(client, session_factory)
    r = client.post(f"/api/jobs/{pid}/google-check", headers=h)
    assert r.status_code == 200 and r.json()["answer"] == "listed" and r.json()["hits"][0]["publisher"] == "LinkedIn"
    assert len(seen) == 1 and seen[0].url.params["query"].startswith("Senior ML Engineer at Acme")
    assert "secret-key" not in str(seen[0].url)
    assert client.get(f"/api/jobs/{pid}", headers=h).json()["status"] == "new"  # nothing about the job changed


@pytest.mark.parametrize(("title", "place", "asked"), [
    ("2027 Campus Hire_Engineer_SW", "Greater Hyderabad Area", "2027 Campus Hire Engineer SW at Acme in Hyderabad"),
    ("Motor Control Engineer", "Noida (On-site)", "Motor Control Engineer at Acme in Noida"),
    ("Data Scientist", "Gurugram, Haryana, India", "Data Scientist at Acme in Gurugram"),
    ("Data Scientist", None, "Data Scientist at Acme in India"),
])
def test_it_asks_in_words_google_knows(monkeypatch, settings, title, place, asked):
    """An alert email's "Noida (On-site)" found nothing, and the app said the job wasn't listed."""
    settings(jsearch_api_key="k")
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"data": {"jobs": []}}))
    S.google_lookup(title, "Acme", place)
    assert calls[0].url.params["query"] == asked


def test_a_miss_is_reported_as_weak_evidence_and_closes_nothing(client, session_factory, monkeypatch, settings):
    settings(jsearch_api_key="k")
    _mock(monkeypatch, lambda r: httpx.Response(200, json={"status": "OK", "data": {"jobs": [job("Chef", "Elsewhere")]}}))
    h, pid = _ask(client, session_factory)
    body = client.post(f"/api/jobs/{pid}/google-check", headers=h).json()
    assert body == {"answer": "not_listed", "hits": []}
    posting = client.get(f"/api/jobs/{pid}", headers=h).json()
    assert posting["status"] == "new" and not posting.get("closed_at")


def test_it_counts_against_the_months_200_and_stops_at_190(client, session_factory, monkeypatch, settings, tmp_path):
    settings(jsearch_api_key="k")
    (tmp_path / "jsearch-usage.json").write_text(json.dumps({"month": datetime.now(UTC).strftime("%Y-%m"), "used": 190}))
    calls = _mock(monkeypatch, lambda r: httpx.Response(200, json={"data": {"jobs": []}}))
    h, pid = _ask(client, session_factory)
    r = client.post(f"/api/jobs/{pid}/google-check", headers=h)
    assert r.status_code == 502 and "used up" in r.json()["detail"] and calls == []
