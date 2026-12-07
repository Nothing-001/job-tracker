from .conftest import PASSWORD, register


def test_register_login_me(client):
    register(client)
    r = client.post("/api/auth/login", data={"username": "KUSH@example.com", "password": PASSWORD})
    assert r.status_code == 200
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/auth/me", headers=h).json()["name"] == "Kush"
    assert client.post("/api/auth/login", data={"username": "kush@example.com", "password": "nope12345"}).status_code == 401
    assert client.get("/api/auth/me").status_code == 401


def test_duplicate_register(client):
    register(client)
    r = client.post("/api/auth/register", json={"email": "kush@example.com", "name": "K", "password": PASSWORD})
    assert r.status_code == 409


def test_application_flow_and_auto_status(client):
    h = register(client)
    res = client.post("/api/resumes", json={"name": "RL + CNN"}, headers=h).json()
    a = client.post(
        "/api/applications",
        json={"company": "Adobe", "role": "MTS", "role_type": "sde", "status": "applied", "resume_version_id": res["id"],
              "applied_on": "2026-11-18"},
        headers=h,
    ).json()
    assert a["applied_on"] == "2026-11-18"
    assert a["resume_name"] == "RL + CNN"

    r = client.post(f"/api/applications/{a['id']}/rounds", json={"round_type": "oa"}, headers=h)
    assert r.status_code == 201
    assert client.get(f"/api/applications/{a['id']}", headers=h).json()["status"] == "oa"

    r2 = client.post(
        f"/api/applications/{a['id']}/rounds",
        json={"round_type": "dsa", "struggled_topics": ["DP ", "dp", "Graphs"]},
        headers=h,
    ).json()
    assert r2["struggled_topics"] == ["dp", "graphs"]
    detail = client.get(f"/api/applications/{a['id']}", headers=h).json()
    assert detail["status"] == "interviewing"
    assert detail["round_count"] == 2
    assert any("oa → interviewing" in e["detail"] for e in detail["events"])

    client.patch(f"/api/rounds/{r2['id']}", json={"outcome": "failed"}, headers=h)
    client.patch(f"/api/applications/{a['id']}", json={"status": "rejected"}, headers=h)

    stats = client.get("/api/analytics", headers=h).json()
    assert stats["funnel"] == {"applied": 1, "shortlisted": 1, "interviewed": 1, "offers": 0}
    assert stats["top_struggled_topics"][0]["failed_count"] == 1
    assert stats["by_resume"][0]["key"] == "RL + CNN"

    rounds = client.get("/api/rounds", headers=h).json()
    assert len(rounds) == 2 and rounds[0]["company"] == "Adobe"


def test_wishlist_excluded_from_rates(client):
    h = register(client)
    client.post("/api/applications", json={"company": "Samsung R&D", "role": "SWE"}, headers=h)
    stats = client.get("/api/analytics", headers=h).json()
    assert stats["total"] == 1 and stats["funnel"]["applied"] == 0


def test_users_are_isolated(client):
    h1 = register(client, "a@example.com")
    h2 = register(client, "b@example.com")
    a = client.post("/api/applications", json={"company": "Microsoft", "role": "SWE"}, headers=h1).json()
    res = client.post("/api/resumes", json={"name": "mine"}, headers=h1).json()
    assert client.get(f"/api/applications/{a['id']}", headers=h2).status_code == 404
    assert client.get("/api/applications", headers=h2).json() == []
    assert client.delete(f"/api/applications/{a['id']}", headers=h2).status_code == 404
    r = client.post("/api/applications", json={"company": "X", "role": "Y", "resume_version_id": res["id"]}, headers=h2)
    assert r.status_code == 422


def test_search_and_delete_resume_detaches(client):
    h = register(client)
    res = client.post("/api/resumes", json={"name": "v1"}, headers=h).json()
    a = client.post(
        "/api/applications",
        json={"company": "Cars24", "role": "Data Scientist", "location": "Gurgaon", "resume_version_id": res["id"]},
        headers=h,
    ).json()
    client.post("/api/applications", json={"company": "Apple", "role": "Firmware Intern"}, headers=h)
    assert [x["company"] for x in client.get("/api/applications?q=gurg", headers=h).json()] == ["Cars24"]
    assert client.delete(f"/api/resumes/{res['id']}", headers=h).status_code == 204
    assert client.get(f"/api/applications/{a['id']}", headers=h).json()["resume_version_id"] is None


# ---------------- regressions found in the cross-check ----------------
def test_long_passwords_are_rejected_not_500(client):
    r = client.post("/api/auth/register", json={"email": "a@example.com", "name": "A", "password": "p" * 100})
    assert r.status_code == 422 and "72 bytes" in r.text
    r = client.post("/api/auth/register", json={"email": "b@example.com", "name": "B", "password": "密码" * 30})
    assert r.status_code == 422
    register(client)
    r = client.post("/api/auth/login", data={"username": "kush@example.com", "password": "p" * 100})
    assert r.status_code == 401
    # exactly 72 bytes still works end to end
    h = register(client, "c@example.com", password="Ab1-" * 18)
    assert client.get("/api/auth/me", headers=h).status_code == 200
    assert client.post("/api/auth/login", data={"username": "c@example.com", "password": "Ab1-" * 18}).status_code == 200


def test_nulls_for_required_fields_are_422_and_never_corrupt_data(client):
    h = register(client)
    a = client.post("/api/applications", json={"company": "Adobe", "role": "MTS"}, headers=h).json()
    for field in ("company", "role", "role_type", "status"):
        r = client.patch(f"/api/applications/{a['id']}", json={field: None}, headers=h)
        assert r.status_code == 422, (field, r.text)
    assert client.patch(f"/api/applications/{a['id']}", json={"notes": None}, headers=h).status_code == 200
    rd = client.post(f"/api/applications/{a['id']}/rounds", json={"round_type": "dsa"}, headers=h).json()
    for field in ("round_type", "outcome", "struggled_topics"):
        r = client.patch(f"/api/rounds/{rd['id']}", json={field: None}, headers=h)
        assert r.status_code == 422, (field, r.text)
    # the application page still loads after all of that
    assert client.get(f"/api/applications/{a['id']}", headers=h).status_code == 200


def test_only_http_links_are_stored(client):
    h = register(client)
    bad = "javascript:alert(1)"
    assert client.post("/api/applications", json={"company": "X", "role": "Y", "job_url": bad}, headers=h).status_code == 422
    a = client.post("/api/applications", json={"company": "X", "role": "Y", "job_url": "https://x.com/j"}, headers=h).json()
    assert client.patch(f"/api/applications/{a['id']}", json={"job_url": bad}, headers=h).status_code == 422
    assert client.patch(f"/api/applications/{a['id']}", json={"job_url": ""}, headers=h).json()["job_url"] is None
    assert client.post("/api/resumes", json={"name": "r", "link": bad}, headers=h).status_code == 422
    assert client.post("/api/resumes", json={"name": "r", "link": "https://drive.google.com/x"}, headers=h).status_code == 201


def test_applied_date_is_only_set_when_it_is_known(client):
    """An applied date is filled in only when moving a card to Applied (that's usually the day you apply).
    Logging an application after the fact, or jumping straight to an OA or a rejection, leaves it blank instead of
    recording the wrong day."""
    from datetime import date

    h = register(client)
    logged = client.post("/api/applications", json={"company": "Apple", "role": "Intern", "status": "applied"}, headers=h).json()
    assert logged["applied_on"] is None  # added after the fact with no date: unknown, not today
    a = client.post("/api/applications", json={"company": "Samsung", "role": "SWE"}, headers=h).json()
    assert a["status"] == "wishlist" and a["applied_on"] is None
    client.post(f"/api/applications/{a['id']}/rounds", json={"round_type": "oa"}, headers=h)
    d = client.get(f"/api/applications/{a['id']}", headers=h).json()
    assert d["status"] == "oa" and d["applied_on"] is None  # an OA invite says nothing about when you applied
    b = client.post("/api/applications", json={"company": "Z", "role": "Y"}, headers=h).json()
    assert client.patch(f"/api/applications/{b['id']}", json={"status": "rejected"}, headers=h).json()["applied_on"] is None
    c = client.post("/api/applications", json={"company": "C", "role": "R"}, headers=h).json()
    moved = client.patch(f"/api/applications/{c['id']}", json={"status": "applied"}, headers=h).json()
    assert moved["applied_on"] == date.today().isoformat()  # moved to Applied: today
    kept = client.patch(f"/api/applications/{logged['id']}", json={"applied_on": "2026-11-18"}, headers=h).json()
    assert kept["applied_on"] == "2026-11-18"


def test_deleting_base_resume_keeps_tailored_children(client):
    h = register(client)
    base = client.post("/api/resumes", json={"name": "base", "content": "x"}, headers=h).json()
    a = client.post("/api/applications", json={"company": "Q", "role": "R"}, headers=h).json()
    # simulate a tailored child the way the AI endpoint creates it
    from app.models import ResumeVersion
    from app.db import get_db
    from app.main import app as fastapi_app
    db = next(fastapi_app.dependency_overrides[get_db]())
    db.add(ResumeVersion(user_id=1, name="base → Q", content="y", parent_id=base["id"], application_id=a["id"]))
    db.commit()
    db.close()
    assert client.delete(f"/api/resumes/{base['id']}", headers=h).status_code == 204
    left = client.get("/api/resumes", headers=h).json()
    assert [(r["name"], r["parent_id"]) for r in left] == [("base → Q", None)]
