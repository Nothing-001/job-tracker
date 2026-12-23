"""What the Sources tab says when a careers site can't be reached, and how long that takes."""

import httpx

from app.services import sources as S
from app.services.fetching import PlannedSource, fetch_one

from .conftest import register
from .test_discovery import _prefs, _refresh

TERMS = S.SearchTerms(queries=["engineer"], places=["Noida"], india=True, remote_ok=False)


def _fails_with(monkeypatch, error: Exception):
    def boom(request):
        raise error

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(boom))
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])
    res, raws = fetch_one(PlannedSource("jibe:careers.example.com", "Example", None), TERMS, {})
    assert raws == [] and not res.ok
    return res


def test_a_site_that_never_connects_says_so(monkeypatch):
    res = _fails_with(monkeypatch, httpx.ConnectTimeout("timed out"))
    assert res.unreachable
    assert "didn't answer from this network" in res.error and "10 seconds" in res.error
    assert "next check" in res.error


def test_a_site_that_connects_then_goes_silent_says_so(monkeypatch):
    res = _fails_with(monkeypatch, httpx.ReadTimeout("timed out"))
    assert res.unreachable
    assert "connected but didn't answer in time" in res.error and "next check" in res.error


def test_another_connection_failure_keeps_its_short_message(monkeypatch):
    res = _fails_with(monkeypatch, httpx.ConnectError("refused"))
    assert res.error == "Example: couldn't connect." and res.unreachable


def test_an_answer_of_not_found_is_not_unreachable(monkeypatch):
    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(lambda r: httpx.Response(404, json={})))
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])
    res, _ = fetch_one(PlannedSource("greenhouse:nope", "Nope", None), TERMS, {})
    assert not res.ok and not res.unreachable


def test_the_sources_tab_gets_the_flag(client, monkeypatch, settings):
    def handler(request):
        if request.url.host == "boards-api.greenhouse.io":
            raise httpx.ConnectTimeout("timed out")
        return httpx.Response(404, json={})

    monkeypatch.setattr(S.polite, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(S.polite, "_resolve", lambda host: ["93.184.216.34"])
    settings(adzuna_app_id=None, adzuna_app_key=None, jooble_api_key=None)
    h = register(client)
    _prefs(client, h, use_adzuna=False, career_sites=["greenhouse:acme"])
    _refresh(client, h)
    src = client.get("/api/jobs/sources", headers=h).json()
    bad = next(c for c in src["custom"] if c["token"] == "greenhouse:acme")
    assert bad["ok"] is False and bad["unreachable"] is True and "didn't answer from this network" in bad["error"]


def test_the_message_names_the_real_connect_limit(monkeypatch):
    monkeypatch.setattr(S.polite, "CONNECT_TIMEOUT", 7.0)
    assert "7 seconds" in _fails_with(monkeypatch, httpx.ConnectTimeout("x")).error
