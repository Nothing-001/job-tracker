import base64
import email
from datetime import date, datetime, timedelta

from .conftest import FakeLLM, connect_gmail, gmail_message, register


def _decode(raw: str) -> email.message.Message:
    return email.message_from_bytes(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))


def test_contacts_crud_and_validation(client):
    h = register(client)
    c = client.post("/api/contacts", json={"name": "Priya", "email": "Priya@Samsung.com", "company": "Samsung", "relation": "recruiter"}, headers=h)
    assert c.status_code == 201 and c.json()["email"] == "priya@samsung.com"
    assert client.post("/api/contacts", json={"name": "P", "email": "priya@samsung.com"}, headers=h).status_code == 409
    assert client.post("/api/contacts", json={"name": "P", "email": "not-an-email"}, headers=h).status_code == 422
    assert client.post("/api/contacts", json={"name": "A\r\nBcc: x@y.z", "email": "a@b.co"}, headers=h).status_code == 422
    cid = c.json()["id"]
    assert client.put(f"/api/contacts/{cid}", json={"name": "Priya S", "email": "priya@samsung.com", "relation": "referral"}, headers=h).json()["relation"] == "referral"
    assert client.delete(f"/api/contacts/{cid}", headers=h).status_code == 204


def test_send_requires_connected_account(client):
    h = register(client)
    d = client.post("/api/outreach/drafts", json={"to_email": "hr@acme.io", "subject": "Hi", "body": "Hello"}, headers=h).json()
    r = client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    assert r.status_code == 422 and "Connect a Gmail account" in r.json()["detail"]


def test_draft_edit_send_and_log(client, google):
    h = register(client)
    connect_gmail(client, h, google)
    app_ = client.post("/api/applications", json={"company": "Adobe", "role": "MTS", "status": "applied"}, headers=h).json()
    c = client.post("/api/contacts", json={"name": "Ravi", "email": "ravi@adobe.com", "company": "Adobe"}, headers=h).json()
    d = client.post("/api/outreach/drafts", json={"contact_id": c["id"], "application_id": app_["id"], "kind": "follow_up",
                                                  "subject": "Following up", "body": "Hi Ravi"}, headers=h).json()
    assert d["status"] == "draft" and d["account_email"] == "kush@gmail.com" and google.sent == []  # nothing sent yet
    assert client.patch(f"/api/outreach/drafts/{d['id']}", json={"subject": "Bad\nBcc: evil@x.io"}, headers=h).status_code == 422
    client.patch(f"/api/outreach/drafts/{d['id']}", json={"body": "Hi Ravi, quick follow-up on my MTS application."}, headers=h)
    sent = client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h).json()
    assert sent["status"] == "sent" and len(google.sent) == 1
    msg = _decode(google.sent[0]["raw"])
    assert msg["To"] == "Ravi <ravi@adobe.com>" and msg["Subject"] == "Following up" and "kush@gmail.com" in msg["From"]
    assert "quick follow-up" in msg.get_payload(decode=True).decode()
    assert client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h).status_code == 422  # no double send
    events = client.get(f"/api/applications/{app_['id']}", headers=h).json()["events"]
    assert any("Emailed Ravi" in e["detail"] for e in events)
    assert client.get("/api/contacts", headers=h).json()[0]["last_contacted_at"]


def test_reply_threads_and_daily_cap(client, google, settings):
    h = register(client)
    acct = connect_gmail(client, h, google)
    google.messages["r1"] = gmail_message("r1", "Ana <ana@stripe.com>", "Quick chat about the SWE role?", "Are you free Friday?", thread="thr-9")
    client.post(f"/api/gmail/accounts/{acct['id']}/sync", headers=h)
    em = client.get("/api/emails", headers=h).json()[0]
    d = client.post("/api/outreach/drafts", json={"reply_to_email_id": em["id"], "kind": "reply", "body": "Friday works."}, headers=h).json()
    assert d["subject"] == "Re: Quick chat about the SWE role?" and d["to_email"] == "ana@stripe.com"
    client.post(f"/api/outreach/drafts/{d['id']}/send", headers=h)
    sent = google.sent[-1]
    assert sent["threadId"] == "thr-9" and _decode(sent["raw"])["In-Reply-To"] == "<r1@mail.example>"
    settings(outreach_daily_limit=1)
    d2 = client.post("/api/outreach/drafts", json={"to_email": "x@y.io", "subject": "Hi", "body": "Hello"}, headers=h).json()
    assert client.post(f"/api/outreach/drafts/{d2['id']}/send", headers=h).status_code == 429


class DraftAI(FakeLLM):
    def complete_json(self, system, prompt, schema, **kw):
        if set(schema["properties"]) == {"subject", "body"} and "Under 150 words" in prompt:
            assert "Adobe" in prompt
            return {"subject": "Thank you — MTS interview", "body": "Hi [Name], thank you for your time today. — Kush"}
        return super().complete_json(system, prompt, schema)


def test_ai_draft(client):
    from app.llm import get_llm
    from app.main import app

    app.dependency_overrides[get_llm] = lambda: DraftAI()
    h = register(client)
    a = client.post("/api/applications", json={"company": "Adobe", "role": "MTS"}, headers=h).json()
    d = client.post("/api/outreach/drafts", json={"to_email": "ravi@adobe.com", "application_id": a["id"], "kind": "thank_you", "generate": True}, headers=h)
    assert d.status_code == 201 and d.json()["subject"].startswith("Thank you")


def test_suggestions(client, db):
    from app.models import Application

    h = register(client)
    a = client.post("/api/applications", json={"company": "Adobe", "role": "MTS", "status": "applied"}, headers=h).json()
    row = db.get(Application, a["id"])
    row.applied_on = date.today() - timedelta(days=12)
    db.commit()
    b = client.post("/api/applications", json={"company": "Cars24", "role": "DS", "status": "applied"}, headers=h).json()
    yesterday = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    client.post(f"/api/applications/{b['id']}/rounds", json={"round_type": "dsa", "scheduled_at": yesterday}, headers=h)
    kinds = {(s["company"], s["kind"]) for s in client.get("/api/outreach/suggestions", headers=h).json()}
    assert kinds == {("Adobe", "follow_up"), ("Cars24", "thank_you")}
