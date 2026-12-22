from .conftest import PASSWORD, register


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


def test_oversized_body_rejected(client):
    h = register(client)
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


def test_every_way_of_setting_a_password_has_the_same_rules(client):
    from app.security import password_problem

    h = register(client)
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


def test_logout_everywhere(client):
    h = register(client)
    assert client.post("/api/auth/logout-all", headers=h).status_code == 204
    assert client.get("/api/auth/me", headers=h).status_code == 401


def test_oauth_state_is_not_a_login_token(client):
    from app.security import create_signed_state

    h = register(client)
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    state = create_signed_state(uid, "gmail")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {state}"}).status_code == 401


def test_delete_account_removes_everything(client, db):
    from app.models import Application, User

    h = register(client)
    client.post("/api/applications", json={"company": "Adobe", "role": "MTS"}, headers=h)
    assert client.post("/api/auth/delete-account", json={"password": "nope"}, headers=h).status_code == 403
    assert client.post("/api/auth/delete-account", json={"password": PASSWORD}, headers=h).status_code == 204
    assert db.query(User).count() == 0 and db.query(Application).count() == 0
    assert client.get("/api/auth/me", headers=h).status_code == 401
