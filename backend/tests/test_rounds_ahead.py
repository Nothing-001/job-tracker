"""A round is ahead of you until you say how it went, or until the application is over. Upcoming, the board's Next up, the
morning summary and your calendar all go by that one rule (pipeline.STILL_ON)."""

from datetime import date, datetime, time, timedelta

import pytest
from sqlalchemy import select

from app.models import User
from app.services import reminders
from app.user_settings import preferences_of

TOMORROW = date.today() + timedelta(days=1)


@pytest.fixture
def shown(client, db, h):
    """Where a round shows, after `app` changes to the application and `round_` to the round."""
    made = client.post("/api/applications", json={"company": "Acme", "role": "SDE", "status": "interviewing"}, headers=h).json()
    client.post("/api/calendar", json={"tz": "Asia/Kolkata"}, headers=h)
    feed = client.get("/api/calendar", headers=h).json()["path"]

    def ask(day=TOMORROW, app=None, round_=None):
        at = datetime.combine(day, time(10, 30)).isoformat()
        r = client.post(f"/api/applications/{made['id']}/rounds", json={"round_type": "hr", "title": "Final round", "scheduled_at": at},
                        headers=h).json()
        assert client.patch(f"/api/applications/{made['id']}", json=app or {}, headers=h).status_code == 200
        assert client.patch(f"/api/rounds/{r['id']}", json=round_ or {}, headers=h).status_code == 200
        db.expire_all()
        user = db.scalar(select(User))
        summary = reminders.summary(db, user, preferences_of(db, user), day)
        db.commit()  # preferences_of may have made the account's settings, and on Postgres a request waits for them until they're saved
        return {
            "upcoming": len(client.get("/api/rounds", headers=h).json()) == 1,
            "next up": client.get("/api/overview/board", headers=h).json()["next"] is not None,
            "summary": bool(summary) and "Final round" in summary["body"],
            "calendar": "Final round" in client.get(feed).text,
        }
    return ask


@pytest.mark.parametrize("status", ["interviewing", "offer"])
def test_a_round_shows_everywhere_while_the_application_goes_on(shown, status):
    assert shown(app={"status": status}) == {"upcoming": True, "next up": True, "summary": True, "calendar": True}


@pytest.mark.parametrize("status", ["rejected", "withdrawn", "ghosted"])
def test_a_round_that_wont_happen_shows_nowhere(shown, status):
    assert shown(app={"status": status}) == {"upcoming": False, "next up": False, "summary": False, "calendar": False}


@pytest.mark.parametrize("done", [{"day": date.today() - timedelta(days=3), "app": {"status": "rejected"}}, {"round_": {"outcome": "cleared"}}])
def test_a_past_or_decided_round_stays_in_the_calendar_only(shown, done):
    assert shown(**done) == {"upcoming": False, "next up": False, "summary": False, "calendar": True}
