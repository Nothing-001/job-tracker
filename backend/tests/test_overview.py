"""The numbers around the pages: beside the menu, above the board and at the top of Discover, each in one small answer."""

from datetime import datetime, timedelta

from sqlalchemy import event, select

from app.models import Alert, EmailMessage, GmailAccount, User, UserSettings, utcnow
from app.services import discovery

from .test_discovery import _prefs


def _get(client, h, page):
    r = client.get(f"/api/overview/{page}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _inbox(db, email="me@gmail.com", **more):
    account = GmailAccount(user_id=db.scalar(select(User.id)), email=email, refresh_token_enc="x", **more)
    db.add(account)
    db.commit()
    return account


def test_a_new_account_has_nothing_to_show(client, h):
    side = _get(client, h, "sidebar")
    assert (side["jobs"], side["outreach"], side["alerts"], side["inboxes"]) == (0, 0, 0, [])
    assert _get(client, h, "board") == {"matches": 0, "updates": 0, "next": None}
    top = _get(client, h, "discover")
    assert (top["last_checked"], top["checking"], top["google"]) == (None, False, False)


def test_the_sidebar_says_what_needs_you(client, db, h):
    old = (datetime.now() - timedelta(days=20)).date().isoformat()
    client.post("/api/applications", json={"company": "Acme", "role": "SDE", "status": "applied", "applied_on": old}, headers=h)
    db.add(Alert(user_id=db.scalar(select(User.id)), kind="backup", title="The backup failed", detail="disk full", url="/settings"))
    _inbox(db, status="reauth", last_error="Google ended the connection")
    side = _get(client, h, "sidebar")
    assert side["outreach"] == len(client.get("/api/outreach/suggestions", headers=h).json())
    assert side["alerts"] == 1
    assert [(i["email"], i["status"], i["last_error"]) for i in side["inboxes"]] == [
        ("me@gmail.com", "reauth", "Google ended the connection")]
    assert "refresh_token_enc" not in side["inboxes"][0]


def test_the_board_counts_this_weeks_emails_and_names_the_next_round(client, db, h):
    account = _inbox(db)

    def email(n, category, days):
        db.add(EmailMessage(user_id=account.user_id, account_id=account.id, gmail_id=str(n), category=category, from_email="hr@acme.io",
                            subject="x", received_at=utcnow() - timedelta(days=days)))

    for n, (category, days) in enumerate([("offer", 1), ("rejection", 6), ("offer", 8), ("job_alert", 1), ("other", 1)]):
        email(n, category, days)
    db.commit()
    app = client.post("/api/applications", json={"company": "Acme", "role": "SDE"}, headers=h).json()["id"]

    def plan(hours, **more):
        at = (datetime.now() + timedelta(hours=hours)).isoformat(timespec="seconds")
        client.post(f"/api/applications/{app}/rounds", json={"round_type": "dsa", "scheduled_at": at, **more}, headers=h)

    plan(-5, title="Over")
    plan(50, title="Later")
    plan(3, title="Off", outcome="failed")
    plan(26, title="Next")
    board = _get(client, h, "board")
    assert board["updates"] == 2
    assert (board["next"]["title"], board["next"]["company"], board["next"]["application_id"]) == ("Next", "Acme", app)
    plan(-0.5, title="On now")  # a round stays "next up" for its first hour
    assert _get(client, h, "board")["next"]["title"] == "On now"


def test_discover_opens_without_the_sources_report(client, db, h, fake_llm):
    _prefs(client, h, career_sites=["greenhouse:acme", "lever:acme"], use_adzuna=False, min_score=40, ai_per_run=7)
    before = _get(client, h, "discover")["planned"]
    _prefs(client, h, career_sites=["greenhouse:acme"], use_adzuna=False, min_score=40, min_pay=8, ai_per_run=7)
    checked = utcnow()
    us = db.scalar(select(UserSettings))
    us.discovery_ran_at, us.discovery_report = checked, {"sources": [{"token": "greenhouse:acme"}] * 500}
    db.commit()
    asked: list[str] = []
    listen = lambda conn, cursor, statement, *a: asked.append(statement)  # noqa: E731
    event.listen(db.get_bind(), "before_cursor_execute", listen)
    try:
        top = _get(client, h, "discover")
    finally:
        event.remove(db.get_bind(), "before_cursor_execute", listen)
    assert top["planned"] == before - 1 and (top["min_score"], top["min_pay"]) == (40, 8) and top["ai_per_run"] == 7 and top["ai"] is True
    assert top["last_checked"][:19] == checked.isoformat()[:19]
    assert asked and not any("discovery_report" in s for s in asked)  # a quarter of a megabyte, for the Sources tab only


def test_a_check_is_reported_in_short(client, h):
    """The website asks how a check is going every moment: the last answer has its numbers, not every source's own."""
    one = {"ok": True, "skipped": None}
    result = discovery.DiscoveryResult(90, 4, 2, [], sources=[one, {"ok": False, "skipped": None}, {"ok": False, "skipped": "robots"}])
    assert result.in_short() == {"sources": 3, "failed": 1, "fetched": 90, "added": 4, "ai_scored": 2}
