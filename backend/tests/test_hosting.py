"""Running behind a public link (Tailscale Funnel): sign-ups closed, no API docs, never with the development secret,
and form filling only on the laptop."""

from app.config import DEV_SECRET, get_settings

from .conftest import register

PROXIED = {"X-Forwarded-For": "203.0.113.9"}


def test_sign_ups_close_once_the_owner_exists(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "allow_registration", False)
    assert client.get("/api/auth/options").json() == {"registration_open": True}  # the first account is the owner
    register(client)
    assert client.get("/api/auth/options").json() == {"registration_open": False}
    r = client.post("/api/auth/register", json={"email": "x@example.com", "name": "X", "password": "Tr4ck!ng-jobs-2027"})
    assert r.status_code == 403 and "Sign-ups are closed" in r.json()["detail"]
    monkeypatch.setattr(get_settings(), "allow_registration", True)
    assert client.get("/api/auth/options").json() == {"registration_open": True}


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


def test_form_filling_starts_only_on_the_laptop(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "jwt_secret", "a-real-secret-" * 4)
    h = register(client)
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1"},
                    headers=h).json()
    r = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers={**h, **PROXIED})
    assert r.status_code == 409 and "computer that runs Job Tracker" in r.json()["detail"]
    assert client.get(f"/api/applications/{a['id']}", headers={**h, **PROXIED}).json()["company"] == "Acme"  # the rest works
