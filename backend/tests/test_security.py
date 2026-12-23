from app.models import Application, User
from app.security import create_signed_state, password_problem

from .conftest import PASSWORD, REAL_DUMMY, REAL_HASHER, register


def test_security_headers(client):
    r = client.get("/api/health")
    for h, v in {
        "x-content-type-options": "nosniff",
        "x-frame-options": "DENY",
        "referrer-policy": "no-referrer",
        "cache-control": "no-store",
    }.items():
        assert r.headers.get(h) == v, h
    assert "default-src 'none'" in r.headers["content-security-policy"]


def test_oversized_body_rejected(client, h):
    r = client.post("/api/applications", content=b"x" * 2_100_000,
                    headers={**h, "content-type": "application/json"})
    assert r.status_code == 413


def test_cors_only_allows_configured_origin(client):
    ok = client.options("/api/health", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    bad = client.options("/api/health", headers={"Origin": "http://evil.example", "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers


def test_login_is_rate_limited(client):
    register(client)
    codes = [client.post("/api/auth/login", data={"username": "kush@example.com", "password": "wrong-pass-1"}).status_code
             for _ in range(12)]
    assert codes[:10] == [401] * 10 and codes[-1] == 429
    # unknown emails get the same answer as wrong passwords (no account enumeration)
    r = client.post("/api/auth/login", data={"username": "nobody@example.com", "password": "whatever-123"})
    assert r.status_code == 401 and r.json()["detail"] == "Incorrect email or password"


def test_weak_passwords_rejected(client):
    for pw in ("password123", "12345678", "aaaaaaaaaa", "kushkush"):
        r = client.post("/api/auth/register", json={"email": "kushkush@example.com", "name": "K", "password": pw})
        assert r.status_code == 422, pw


def test_every_way_of_setting_a_password_has_the_same_rules(client, h):
    for pw in ("short", "x1" * 40, "password123", "aaaaaaaaaa", "Kush"):
        assert password_problem(pw, "kush@example.com"), pw
        body = {"current_password": PASSWORD, "new_password": pw}
        assert client.post("/api/auth/change-password", json=body, headers=h).status_code == 422, pw
    assert password_problem("a-decent-passphrase-9", "kush@example.com") is None


def test_change_password_revokes_other_sessions(client):
    old = register(client)
    r = client.post("/api/auth/change-password", json={"current_password": "wrong", "new_password": "N3w-secret-pass"}, headers=old)
    assert r.status_code == 403
    r = client.post("/api/auth/change-password", json={"current_password": PASSWORD, "new_password": "N3w-secret-pass"}, headers=old)
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=old).status_code == 401
    assert client.get("/api/auth/me", headers=new).status_code == 200
    assert client.post("/api/auth/login", data={"username": "kush@example.com", "password": "N3w-secret-pass"}).status_code == 200


def test_logout_everywhere(client, h):
    assert client.post("/api/auth/logout-all", headers=h).status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_oauth_state_is_not_a_login_token(client, h):
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    state = create_signed_state(uid, "gmail")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {state}"}).status_code == 401


def test_delete_account_removes_everything(client, h, db):
    client.post("/api/applications", json={"company": "Adobe", "role": "MTS"}, headers=h)
    assert client.post("/api/auth/delete-account", json={"password": "nope"}, headers=h).status_code == 403
    assert client.post("/api/auth/delete-account", json={"password": PASSWORD}, headers=h).status_code == 204
    assert db.query(User).count() == 0 and db.query(Application).count() == 0
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_passwords_are_hashed_at_full_strength_outside_the_tests():
    assert REAL_HASHER.hash("a password").startswith("$2b$12$")  # bcrypt, 2^12 rounds
    # and what an unknown email is checked against takes as long, so the time doesn't say which emails have accounts
    assert REAL_DUMMY.startswith("$2b$12$") and REAL_HASHER.verify("timing-equaliser-not-a-real-password", REAL_DUMMY)
