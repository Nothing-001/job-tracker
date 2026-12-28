"""Nobody sees or changes another account's rows, whichever route they try. The routes are read from the app itself, so
a new one with an id in its address is tried too (or fails here until it's added to BODIES or OWN_RULES)."""

import re

import pytest

from app.access import NAMES
from app.llm import get_llm
from app.main import app
from app.models import AIOutput, Alert, Contact, EmailMessage, GmailAccount, JobPosting, PushSubscription, User

from .conftest import FakeLLM, register

# What a route needs in its body to get as far as looking for the row.
BODIES = {
    "PATCH /api/emails/{email_id}": {"ignored": True},
    "PATCH /api/gmail/accounts/{account_id}": {"is_default_sender": True},
    "PATCH /api/jobs/{posting_id}": {"status": "saved"},
    "PATCH /api/outreach/drafts/{did}": {"subject": "Changed"},
    "POST /api/applications/{app_id}/answer": {"question": "Why us?"},
    "POST /api/applications/{app_id}/rounds": {"round_type": "oa"},
    "POST /api/applications/{app_id}/tailor": {"resume_id": 1},
    "POST /api/applications/{app_id}/autofill/answers": {"id": 1, "answer": "Yes"},
    "POST /api/jobs/{posting_id}/label": {"label": 2},
    "PUT /api/contacts/{cid}": {"name": "Changed", "email": "changed@acme.io"},
    "PUT /api/jobs/{posting_id}/closed": {"closed": True},
    "PUT /api/jobs/{posting_id}/pay": {"text": "18 LPA"},
    "PUT /api/resumes/{resume_id}": {"name": "Changed"},
}
# These don't answer 404: removing a device that isn't yours changes nothing (checked below), and the calendar's
# address is itself the secret (test_calendar.py).
OWN_RULES = {"GET /api/calendar/{token}.ics", "DELETE /api/notifications/devices/{device_id}"}
# Only for the owner's account, so another account is turned away (403) before any row is looked for.
OWNER_ONLY = {"POST /api/resumes/{resume_id}/compile", "POST /api/applications/{app_id}/autofill", "POST /api/applications/{app_id}/autofill/go-on",
              "POST /api/applications/{app_id}/autofill/drafts", "POST /api/applications/{app_id}/autofill/answers"}


def _routes() -> list[str]:
    spec = app.openapi()["paths"]
    return sorted(f"{method.upper()} {path}" for path, methods in spec.items() for method in methods if "{" in path)


@pytest.fixture()
def rows(client, db) -> dict[str, int]:
    """One row of every kind, all belonging to the first account."""
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    h = register(client)
    resume = client.post("/api/resumes", json={"name": "base", "content": "x"}, headers=h).json()["id"]
    job = client.post("/api/applications", json={"company": "Acme", "role": "SDE", "job_url": "https://jobs.lever.co/a/1"},
                      headers=h).json()["id"]
    round_ = client.post(f"/api/applications/{job}/rounds", json={"round_type": "oa"}, headers=h).json()["id"]
    draft = client.post("/api/outreach/drafts", json={"to_email": "hr@acme.io", "subject": "Hi", "body": "Hello"},
                        headers=h).json()["id"]
    uid = db.query(User).one().id
    inbox = GmailAccount(user_id=uid, email="me@gmail.com", refresh_token_enc="x")
    db.add(inbox)
    db.flush()
    made = {
        "output_id": AIOutput(application_id=job, kind="prep"),
        "alert_id": Alert(user_id=uid, kind="backup", title="A", detail="B"),
        "cid": Contact(user_id=uid, name="Asha", email="asha@acme.io"),
        "email_id": EmailMessage(user_id=uid, account_id=inbox.id, gmail_id="m1"),
        "posting_id": JobPosting(user_id=uid, source="greenhouse:acme", external_id="1", dedupe_key="acme|sde", title="SDE",
                                 company="Acme"),
        "device_id": PushSubscription(user_id=uid, endpoint="https://fcm.googleapis.com/x", p256dh="p", auth="a"),
    }
    db.add_all(made.values())
    db.commit()
    return {"app_id": job, "resume_id": resume, "round_id": round_, "did": draft, "account_id": inbox.id,
            **{name: row.id for name, row in made.items()}}


def _id_name(route: str) -> str:
    return re.findall(r"{(\w+)}", route)[0]


def _ask(client, headers, route: str, ident: int):
    method, path = route.split(" ", 1)
    kw = {"json": BODIES.get(route, {})} if method in ("POST", "PUT", "PATCH") else {}
    if route == "POST /api/resumes/{resume_id}/pdf":
        kw = {"files": {"file": ("cv.pdf", b"%PDF-1.4", "application/pdf")}}
    return client.request(method, re.sub(r"{\w+}", str(ident), path), headers=headers, **kw)


def test_another_accounts_rows_look_like_they_dont_exist(client, rows):
    friend = register(client, "friend@example.com")
    routes = [r for r in _routes() if r not in OWN_RULES]
    assert len(routes) >= 35  # fails if reading them from the app ever stops working
    wrong = []
    for route in routes:
        theirs, missing = _ask(client, friend, route, rows[_id_name(route)]), _ask(client, friend, route, 999_999)
        expected = 403 if route in OWNER_ONLY else 404
        if theirs.status_code != expected or theirs.json() != missing.json():
            wrong.append((route, theirs.status_code, theirs.text[:120], missing.status_code, missing.text[:120]))
    assert wrong == []


def test_nothing_of_the_first_account_changes(client, db, rows):
    """The same requests, then a look at the rows themselves: turned away has to mean untouched."""
    friend = register(client, "friend@example.com")
    kinds = [*NAMES, PushSubscription]

    def stored() -> dict[str, list[dict]]:
        db.rollback()
        db.expire_all()
        return {k.__name__: [{c.key: getattr(r, c.key) for c in k.__table__.columns} for r in db.query(k).order_by(k.id)]
                for k in kinds}

    before = stored()
    assert all(before.values())  # there's a row of every kind to lose
    for route in _routes():
        _ask(client, friend, route, rows.get(_id_name(route), 1))
    assert stored() == before


def test_a_request_cant_point_at_someone_elses_row(client, rows):
    friend = register(client, "friend@example.com")
    mine = client.post("/api/applications", json={"company": "B", "role": "SDE"}, headers=friend).json()["id"]
    draft = {"to_email": "a@b.co", "subject": "Hi", "body": "Hello"}
    for method, path, body, field in (
        ("POST", "/api/applications", {"company": "B", "role": "SDE", "resume_version_id": rows["resume_id"]}, "resume_version_id"),
        ("PATCH", f"/api/applications/{mine}", {"resume_version_id": rows["resume_id"]}, "resume_version_id"),
        ("POST", "/api/outreach/drafts", {**draft, "application_id": rows["app_id"]}, "application_id"),
        ("POST", "/api/outreach/drafts", {**draft, "reply_to_email_id": rows["email_id"]}, "reply_to_email_id"),
        ("POST", "/api/outreach/drafts", {**draft, "account_id": rows["account_id"]}, "account_id"),
    ):
        r = client.request(method, path, json=body, headers=friend)
        assert (r.status_code, r.json()["detail"]) == (422, f"{field} does not belong to you"), path
    r = client.post("/api/outreach/drafts", json={**draft, "contact_id": rows["cid"]}, headers=friend)
    assert r.status_code == 404
