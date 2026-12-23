

def test_defaults_come_from_account(client, h):
    s = client.get("/api/settings", headers=h).json()
    assert s["profile"]["email"] == "kush@example.com" and s["profile"]["first_name"] == "Kush"
    assert s["preferences"]["level"] == "fresher" and s["is_owner"] is True
    assert set(s["features"]) == {"gmail", "google_check", "autofill", "scheduler"}


def test_profile_validation_and_save(client, h):
    assert client.put("/api/settings/profile", json={"linkedin_url": "javascript:alert(1)"}, headers=h).status_code == 422
    body = {"first_name": "Kush", "phone": "+91 99999 00000", "linkedin_url": "https://linkedin.com/in/kush", "work_authorized": True}
    assert client.put("/api/settings/profile", json=body, headers=h).status_code == 200
    p = client.get("/api/settings", headers=h).json()["profile"]
    assert p["phone"] == "+91 99999 00000" and p["work_authorized"] is True and p["needs_sponsorship"] is None
    p = client.put("/api/settings/profile", json={"about": "I built a tuning tool."}, headers=h).json()  # a page with only that
    assert (p["about"], p["phone"], p["work_authorized"]) == ("I built a tuning tool.", "+91 99999 00000", True)


def test_preferences_normalise_board_links(client, h):
    body = {"career_sites": ["https://boards.greenhouse.io/Stripe", "greenhouse:figma", "jobs.lever.co/razorpay"],
            "roles": ["  software   engineer ", "Software Engineer", "ml engineer"]}
    r = client.put("/api/settings/preferences", json=body, headers=h)
    assert r.status_code == 200, r.text
    prefs = r.json()
    assert prefs["career_sites"] == ["greenhouse:stripe", "greenhouse:figma", "lever:razorpay"]
    assert prefs["roles"] == ["software engineer", "ml engineer"]
    assert client.put("/api/settings/preferences", json={"career_sites": ["lever:bad slug!"]}, headers=h).status_code == 422


def test_answer_bank(client, h):
    items = [{"question": "Why do you want to join us?", "answer": "Because the work matches my RL project."}]
    assert client.put("/api/settings/answers", json={"items": items}, headers=h).status_code == 200
    assert client.get("/api/settings", headers=h).json()["answers"] == items
