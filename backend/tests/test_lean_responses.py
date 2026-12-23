"""Responses stay small on a phone: list previews, a count for the badge, gzip."""

from app.models import JobPosting

from .conftest import register

LONG = "Build backend services in Python and Go. " * 60  # about 2,400 characters


def _postings(client, db):
    h = register(client)
    uid = client.get("/api/auth/me", headers=h).json()["id"]
    for i, (title, score) in enumerate((("Backend Engineer", 80.0), ("Data Analyst", 20.0))):
        db.add(JobPosting(user_id=uid, source="manual", dedupe_key=f"k{i}", title=title, company="Acme",
                          location="Noida", description=LONG, keyword_score=score))
    db.commit()
    return h


def test_lists_send_a_preview_and_one_posting_has_it_all(client, db):
    h = _postings(client, db)
    jobs = client.get("/api/jobs", headers=h).json()["items"]
    assert len(jobs) == 2
    first = jobs[0]
    assert first["description_full"] is False and first["description"].endswith("…")
    assert len(first["description"]) <= 701 and LONG.startswith(first["description"][:-1])
    one = client.get(f"/api/jobs/{first['id']}", headers=h).json()
    assert one["description"] == LONG and one["description_full"] is True
    assert client.get("/api/jobs/99999", headers=h).status_code == 404


def test_badge_count_matches_the_list(client, db):
    h = _postings(client, db)
    client.put("/api/settings/preferences", json={"roles": ["engineer"], "locations": ["Noida"], "min_score": 50},
               headers=h)
    assert client.get("/api/jobs?min_score=yours", headers=h).json()["total"] == 1
    assert client.get("/api/overview/sidebar", headers=h).json()["jobs"] == 1


def test_big_responses_are_compressed(client, db):
    h = _postings(client, db)
    r = client.get("/api/jobs", headers={**h, "Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers.get("content-encoding") == "gzip"
    assert "content-encoding" not in client.get("/api/health", headers={"Accept-Encoding": "gzip"}).headers  # tiny
