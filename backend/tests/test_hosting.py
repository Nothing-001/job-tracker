"""Running behind a public link (Tailscale Funnel): sign-ups closed, no API docs, never with the development secret,
and form filling only on the laptop."""

from ipaddress import ip_network

import pytest
from fastapi.testclient import TestClient
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import security
from app.autofill import launch
from app.config import DEV_SECRET, get_settings
from app.main import app
from app.services import form_answers

from .conftest import register

VISITOR = "203.0.113.9"  # an address on the internet
PROXIED = {"X-Forwarded-For": VISITOR}
# Every computer has the first address, as this one has its own in Tailscale. No computer has the second: another device's.
OWN, ANOTHERS = "127.0.0.2", "198.51.100.7"


@pytest.fixture()
def link(client, monkeypatch):
    """The app at the phone link's address: Tailscale's proxy, on this computer, asks it, and uvicorn takes over who it says asked."""
    monkeypatch.setattr(get_settings(), "jwt_secret", "a-real-secret-" * 4)
    monkeypatch.setattr(security, "_TAILSCALE", (ip_network(f"{OWN}/32"), ip_network("198.51.100.0/24")))
    return TestClient(ProxyHeadersMiddleware(app), client=("127.0.0.1", 50000))


def test_sign_ups_close_once_the_owner_exists(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert client.get("/api/auth/options").json() == {"registration_open": True, "first": True}  # the first account is the owner
    register(client)
    assert client.get("/api/auth/options").json() == {"registration_open": False, "first": False}
    r = client.post("/api/auth/register", json={"email": "x@example.com", "name": "X", "password": "Tr4ck!ng-jobs-2027"})
    assert r.status_code == 403 and "Sign-ups are closed" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "allow_registration", True)
    assert client.get("/api/auth/options").json() == {"registration_open": True, "first": False}


def test_public_requests_get_no_docs(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "jwt_secret", "a-real-secret-" * 4)
    assert client.get("/openapi.json").status_code == 200  # on this computer
    assert client.get("/openapi.json", headers=PROXIED).status_code == 404
    assert client.get("/docs", headers=PROXIED).status_code == 404
    assert client.get("/api/health", headers=PROXIED).json() == {"ok": True}


def test_public_requests_refused_with_the_development_secret(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "jwt_secret", DEV_SECRET)
    r = client.get("/api/health", headers=PROXIED)
    assert r.status_code == 503 and "JWT_SECRET" in r.json()["detail"]
    assert client.get("/api/health").status_code == 200  # still fine on this computer


@pytest.mark.parametrize("then", ["", "/go-on"])
def test_form_filling_starts_only_on_the_laptop(client, link, monkeypatch, then):
    """At localhost, and at the phone link's address when it's opened on the laptop. Another device can't pass for it."""
    monkeypatch.setattr(launch, "start", lambda *a, **kw: ("It opens here.", []))
    monkeypatch.setattr(form_answers, "follow", lambda *a: None)
    monkeypatch.setattr(launch, "go_on", lambda a: {"state": "looking"})
    h = register(client)
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1"},
                    headers=h).json()
    path = f"/api/applications/{a['id']}"
    assert client.post(f"{path}/autofill{then}", json={}, headers=h).status_code == 200
    assert link.post(f"{path}/autofill{then}", json={}, headers={**h, "X-Forwarded-For": OWN}).status_code == 200
    for sender in (VISITOR, ANOTHERS, f"{OWN}, {VISITOR}", "127.0.0.1", "0.0.0.0", "somebody"):
        r = link.post(f"{path}/autofill{then}", json={}, headers={**h, "X-Forwarded-For": sender})
        assert r.status_code == 409 and "computer that runs Job Tracker" in r.json()["detail"], sender
    monkeypatch.setattr(launch, "is_open", lambda a: True)
    assert link.get(path, headers={**h, "X-Forwarded-For": OWN}).json()["filling"] and not link.get(path, headers={**h, "X-Forwarded-For": ANOTHERS}).json()["filling"]
    assert link.get(path, headers={**h, **PROXIED}).json()["company"] == "Acme"  # the rest works


def test_a_server_that_takes_nothing_over_from_its_proxy_lets_nobody_start_one(client, link, h):
    """uvicorn --no-proxy-headers: every visitor then seems to be on this computer, where the proxy is."""
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE"}, headers=h).json()
    plain = TestClient(app, client=("127.0.0.1", 50000))
    assert plain.post(f"/api/applications/{a['id']}/autofill", json={}, headers={**h, "X-Forwarded-For": OWN}).status_code == 409


def test_the_laptop_gets_no_docs_through_the_link_either(link, monkeypatch):
    """What is judged before anybody has signed in goes by the stricter rule: a proxy, whoever asked."""
    assert link.get("/docs", headers={"X-Forwarded-For": OWN}).status_code == 404
    monkeypatch.setattr(get_settings(), "jwt_secret", DEV_SECRET)
    assert link.get("/api/health", headers={"X-Forwarded-For": OWN}).status_code == 503
