"""Alerts when something stops working, the morning summary, and the "looks ghosted?" prompt."""

from datetime import date, datetime, timedelta

import pytest

from app import alert_setup, scheduler
from app import llm as llm_module
from app.models import Application, ApplicationEvent, GmailAccount, Round, RoundType, Status, User, UserSettings, utcnow
from app.services import alerts, reminders, webpush
from app.user_settings import preferences_of

from .conftest import register
from .test_notifications import _subscribe


@pytest.fixture
def pushes(monkeypatch):
    """Every notification sent, as (endpoint, headers); the push service accepts them all."""
    sent = []

    class Answer:
        status_code, text = 201, ""

    def post(url, content, headers, timeout):
        sent.append((url, headers))
        return Answer()

    monkeypatch.setattr(webpush.httpx, "post", post)
    return sent


@pytest.fixture
def me(client, db):
    h = register(client)
    _subscribe(client, h)
    return h, db.query(User).one()


# ------------------------------------------------------------------ alerts
def test_an_alert_notifies_once_reminds_daily_and_closes_when_fixed(me, db, pushes):
    _, user = me
    a = alerts.open_alert(db, user, "backup", "A database backup failed", "Disk full")
    assert len(pushes) == 1 and a.notified_at is not None
    topic = pushes[0][1]["Topic"]
    assert len(topic) <= 32 and topic.replace("-", "").isalnum()  # what push services accept
    alerts.open_alert(db, user, "backup", "A database backup failed", "Disk still full")
    assert len(pushes) == 1  # still open: no second notice the same day
    a.notified_at = utcnow() - timedelta(hours=25)
    db.commit()
    alerts.open_alert(db, user, "backup", "A database backup failed", "Disk still full")
    assert len(pushes) == 2  # a daily reminder
    assert [x.detail for x in alerts.active(db, user)] == ["Disk still full"]
    assert alerts.resolve(db, user, "backup") == 1 and alerts.active(db, user) == []
    alerts.open_alert(db, user, "backup", "A database backup failed", "Again")
    assert len(pushes) == 3  # a new problem is a new alert


def test_alerts_can_be_turned_off_and_dismissed(client, me, db, pushes):
    h, user = me
    r = client.put("/api/notifications/settings", json={"matches": True, "alerts": False, "digest": True,
                                                         "digest_hour": 8, "time_zone": "", "ghost_after_days": 28},
                   headers=h)
    assert r.status_code == 200 and r.json()["settings"]["alerts"] is False
    alerts.open_alert(db, user, "ai", "The AI isn't answering", "Every AI provider failed")
    assert pushes == []  # recorded, not sent
    shown = client.get("/api/notifications", headers=h).json()["alerts"]
    assert [a["title"] for a in shown] == ["The AI isn't answering"]
    after = client.post(f"/api/notifications/alerts/{shown[0]['id']}/dismiss", headers=h).json()
    assert after["alerts"] == []


def test_gmail_alerts_follow_the_inbox_state(me, db, pushes, session_factory, monkeypatch):
    _, user = me
    acct = GmailAccount(user_id=user.id, email="kush@gmail.com", refresh_token_enc="x", status="reauth",
                        last_error="Google rejected the credentials (invalid_grant).")
    db.add(acct)
    db.commit()
    scheduler._gmail_alerts(db)
    [a] = alerts.active(db, user)
    assert a.kind == "gmail:kush@gmail.com" and "invalid_grant" in a.detail and len(pushes) == 1
    acct.status = "ok"
    db.commit()
    scheduler._gmail_alerts(db)
    assert alerts.active(db, user) == []


def test_ai_alerts_from_how_the_calls_went(me, db, pushes, monkeypatch):
    _, user = me

    class Main:
        name, label = "claude_code", "Claude Code"

    chain = llm_module.LLMChain([Main()])
    t0 = 0.0
    monkeypatch.setattr(llm_module, "_outcomes", [])
    llm_module.record_outcome("claude_code", False, why="Not logged in.")
    llm_module.record_outcome("groq", True)
    scheduler._ai_alerts(db, user, chain, t0)
    assert [a.kind for a in alerts.active(db, user)] == ["ai-main"]  # the backups answered, but Claude Code is broken
    llm_module.record_outcome("claude_code", False, limit=True, why="5-hour limit")  # a usage limit is normal
    llm_module.record_outcome(llm_module.ALL_FAILED, False, why="Groq: too big; Cloudflare: 503")
    monkeypatch.setattr(llm_module, "_outcomes", llm_module._outcomes[-2:])
    scheduler._ai_alerts(db, user, chain, t0)
    assert sorted(a.kind for a in alerts.active(db, user)) == ["ai", "ai-main"]
    monkeypatch.setattr(llm_module, "_outcomes", [])
    llm_module.record_outcome("claude_code", True)
    scheduler._ai_alerts(db, user, chain, t0)
    assert alerts.active(db, user) == []


def test_backup_and_job_check_failures_raise_alerts(client, me, db, pushes, session_factory, monkeypatch):
    from app import backup
    from app.services.discovery import DiscoveryResult

    h, user = me
    client.put("/api/settings/preferences", json={"career_sites": ["greenhouse:acme"]}, headers=h)
    monkeypatch.setattr(scheduler, "SessionLocal", session_factory)

    def broken():
        raise backup.BackupError("The copy failed SQLite's integrity check: page 7")

    monkeypatch.setattr(backup, "backup_if_due", broken)
    monkeypatch.setattr(scheduler, "run_discovery",
                        lambda db, user, llm: DiscoveryResult(0, 0, 0, ["Lever: 503", "Workday: timed out"]))
    monkeypatch.setattr(scheduler, "notify_new_matches", lambda db, user, ids: 0)
    scheduler.run_due_jobs()
    db.expire_all()
    kinds = {a.kind: a for a in alerts.active(db, user)}
    assert set(kinds) == {"backup", "discovery"}
    assert "integrity check" in kinds["backup"].detail and "2 sources failed" in kinds["discovery"].detail


# ------------------------------------------------------------------ morning summary
def _app(db, user, **kw) -> Application:
    a = Application(user_id=user.id, company=kw.pop("company", "Adobe"), role=kw.pop("role", "SDE"), **kw)
    db.add(a)
    db.commit()
    return a


def test_the_morning_summary_lists_today_and_goes_out_once(me, db, pushes, session_factory, monkeypatch):
    _, user = me
    today = date.today()
    a = _app(db, user, status=Status.interviewing, applied_on=today - timedelta(days=5))
    db.add(Round(application_id=a.id, round_type=RoundType.dsa, title="Technical interview", struggled_topics=[],
                 scheduled_at=datetime.combine(today, datetime.min.time()) + timedelta(hours=10, minutes=30)))
    _app(db, user, company="NVIDIA", status=Status.wishlist, deadline=today + timedelta(days=1))
    _app(db, user, company="Microsoft", status=Status.applied, follow_up_on=today - timedelta(days=1),
         applied_on=today - timedelta(days=10))
    db.commit()
    msg = reminders.summary(db, user, preferences_of(db, user), today)
    assert msg["title"] == "Today: 1 round, 1 deadline, 1 follow-up"
    assert msg["body"].splitlines() == ["10:30 Adobe — Technical interview", "Deadline tomorrow: NVIDIA — SDE",
                                        "Follow up: Microsoft — SDE"]
    monkeypatch.setattr(scheduler, "SessionLocal", session_factory)
    monkeypatch.setattr(reminders, "summary_due", lambda us, prefs, now: us.digest_sent_on != now.date())
    assert scheduler._summaries(db) == 1 and len(pushes) == 1
    assert scheduler._summaries(db) == 0 and len(pushes) == 1  # once a day


def test_a_quiet_day_sends_nothing_and_the_hour_is_respected(me, db, pushes):
    _, user = me
    prefs = preferences_of(db, user)
    assert reminders.summary(db, user, prefs, date.today()) is None
    us = db.get(UserSettings, user.id) or UserSettings(user_id=user.id, preferences={})
    assert not reminders.summary_due(us, prefs, datetime(2026, 12, 11, 7, 59))
    assert reminders.summary_due(us, prefs, datetime(2026, 12, 11, 8, 0))
    assert not reminders.summary_due(us, prefs, datetime(2026, 12, 11, 21, 0))  # the laptop was off all day


# ------------------------------------------------------------------ looks ghosted?
def test_quiet_applications_can_be_marked_ghosted_or_snoozed(client, me, db):
    h, user = me
    today = date.today()
    old = _app(db, user, company="Acme", status=Status.applied, applied_on=today - timedelta(days=40))
    old.created_at = utcnow() - timedelta(days=40)
    heard = _app(db, user, company="Globex", status=Status.applied, applied_on=today - timedelta(days=40))
    heard.created_at = utcnow() - timedelta(days=40)
    db.add(ApplicationEvent(application_id=heard.id, kind="email", detail="Email (oa invite)",
                            created_at=utcnow() - timedelta(days=3)))
    _app(db, user, company="Initech", status=Status.wishlist).created_at = utcnow() - timedelta(days=90)
    db.commit()
    quiet = client.get("/api/applications/quiet", headers=h).json()
    assert [(q["company"], q["days"]) for q in quiet] == [("Acme", 40)]
    snoozed = client.post(f"/api/applications/{old.id}/snooze", json={"days": 14}, headers=h).json()
    assert snoozed["ghost_snooze_until"] == str(today + timedelta(days=14))
    assert client.get("/api/applications/quiet", headers=h).json() == []
    done = client.post(f"/api/applications/{old.id}/ghosted", headers=h).json()
    assert done["status"] == "ghosted" and "(no reply)" in done["events"][-1]["detail"]


def test_settings_save_without_resetting_other_preferences(client, me):
    h, _ = me
    assert client.put("/api/notifications/settings", json={"matches": False, "alerts": True, "digest": False,
                                                            "digest_hour": 7, "time_zone": "Asia/Kolkata",
                                                            "ghost_after_days": 21}, headers=h).status_code == 200
    client.put("/api/settings/preferences", json={"roles": ["data scientist"]}, headers=h)  # the job search form
    s = client.get("/api/notifications", headers=h).json()["settings"]
    assert s == {"matches": False, "alerts": True, "digest": False, "alert_setup": True, "digest_hour": 7,
                 "time_zone": "Asia/Kolkata",
                 "ghost_after_days": 21}
    bad = client.put("/api/notifications/settings", json={**s, "time_zone": "Mars/Olympus"}, headers=h)
    assert bad.status_code == 422


def test_backup_status_is_for_the_owner_only(client, me):
    h, _ = me
    assert client.get("/api/settings/backups", headers=h).status_code == 200
    other = register(client, email="friend@example.com")
    assert client.get("/api/settings/backups", headers=other).status_code == 403


# ------------------------------------------------------------------ the daily "set up your job alerts" nudge
def test_the_job_alert_reminder_goes_out_once_a_day_until_everything_is_set_up(me, db, pushes, monkeypatch, tmp_path):
    _, user = me
    monkeypatch.setattr(alert_setup, "progress_file", lambda: tmp_path / "alert-setup.json")
    monkeypatch.setattr(alert_setup, "reminder_due",  # the real once-a-day rule, without the hour
                        lambda prefs, now: alert_setup._read().get("reminded_on") != now.date().isoformat())
    assert scheduler._alert_setup_reminder(db, user) == 1 and len(pushes) == 1
    assert scheduler._alert_setup_reminder(db, user) == 0 and len(pushes) == 1  # once a day
    msg = alert_setup.reminder_message(alert_setup.remaining(db, user.id))
    assert msg is not None and msg["title"].startswith("Job alerts: ") and "Set up job alerts.cmd" in msg["body"]

    alert_setup.save_done({s.id for s in alert_setup.sites()})  # everything marked done
    alert_setup._write({**alert_setup._read(), "reminded_on": "2000-01-01"})  # and it's a new day
    assert scheduler._alert_setup_reminder(db, user) == 0 and len(pushes) == 1  # nothing left to say


def test_a_job_board_that_has_sent_an_alert_email_no_longer_counts_as_to_do(me, db, monkeypatch, tmp_path):
    _, user = me
    monkeypatch.setattr(alert_setup, "progress_file", lambda: tmp_path / "alert-setup.json")
    before = {s.id for s in alert_setup.remaining(db, user.id)}
    assert {"board:linkedin", "board:naukri", "company:sap"} <= before
    monkeypatch.setattr(alert_setup, "alert_coverage", lambda db, uid: {"linkedin": {"emails": 3, "jobs": 5}, "naukri": {"emails": 0, "jobs": 0}})
    alert_setup.save_done({"company:sap"})
    after = {s.id for s in alert_setup.remaining(db, user.id)}
    assert after == before - {"board:linkedin", "company:sap"}  # heard from LinkedIn; SAP marked done; Naukri still to do


def test_the_reminder_waits_for_the_morning_hours_and_can_be_turned_off(me, db, monkeypatch, tmp_path):
    _, user = me
    monkeypatch.setattr(alert_setup, "progress_file", lambda: tmp_path / "alert-setup.json")
    prefs = preferences_of(db, user)
    assert prefs.digest_hour == 8
    assert not alert_setup.reminder_due(prefs, datetime(2026, 12, 22, 7, 59))
    assert alert_setup.reminder_due(prefs, datetime(2026, 12, 22, 8, 0))
    assert not alert_setup.reminder_due(prefs, datetime(2026, 12, 22, 21, 0))  # the laptop was off all day
    alert_setup.mark_reminded(date(2026, 12, 22))
    assert not alert_setup.reminder_due(prefs, datetime(2026, 12, 22, 9, 0))  # already today
    assert alert_setup.reminder_due(prefs, datetime(2026, 12, 23, 9, 0))
    assert not alert_setup.reminder_due(prefs.model_copy(update={"notify_alert_setup": False}), datetime(2026, 12, 23, 9, 0))
    assert alert_setup.reminder_message([]) is None


def test_the_reminder_setting_saves_and_marking_sites_done_keeps_the_reminder_date(client, me, monkeypatch, tmp_path):
    h, _ = me
    monkeypatch.setattr(alert_setup, "progress_file", lambda: tmp_path / "alert-setup.json")
    alert_setup.mark_reminded(date(2026, 12, 22))
    alert_setup.save_done({"board:linkedin"})
    assert alert_setup._read() == {"reminded_on": "2026-12-22", "done": ["board:linkedin"]}
    s = client.get("/api/notifications", headers=h).json()["settings"]
    assert s["alert_setup"] is True
    s["alert_setup"] = False
    assert client.put("/api/notifications/settings", json=s, headers=h).json()["settings"]["alert_setup"] is False
