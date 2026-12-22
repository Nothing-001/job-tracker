from datetime import UTC, date, datetime, timedelta, timezone

from app.services import calendar_feed as C
from app.services import ical

from .conftest import register

IST = timezone(timedelta(hours=5, minutes=30))


def unfold(text: str) -> str:
    return text.replace("\r\n ", "")


def _feed_path(client, h, tz="Asia/Kolkata"):
    r = client.post("/api/calendar", json={"tz": tz}, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["path"]


def _schedule(client, h):
    day = date.today() + timedelta(days=3)
    a = client.post("/api/applications", json={"company": "Apple", "role": "SDE Intern", "status": "interviewing",
                                               "deadline": str(day + timedelta(days=1)),
                                               "follow_up_on": str(day + timedelta(days=5))}, headers=h).json()
    client.post(f"/api/applications/{a['id']}/rounds", json={"round_type": "dsa", "scheduled_at": f"{day}T10:00"}, headers=h)
    client.post(f"/api/applications/{a['id']}/rounds",
                json={"round_type": "hr", "title": "Chat with the hiring manager, Delhi; on Zoom", "outcome": "cleared",
                      "scheduled_at": f"{day - timedelta(days=2)}T15:30"}, headers=h)
    closed = client.post("/api/applications", json={"company": "Gone Corp", "role": "SDE", "status": "rejected",
                                                    "deadline": str(day)}, headers=h).json()
    return day, a, closed


def test_the_feed_is_off_until_turned_on_and_needs_no_sign_in(client):
    h = register(client)
    assert client.get("/api/calendar", headers=h).json()["enabled"] is False
    path = _feed_path(client, h)
    info = client.get("/api/calendar", headers=h).json()
    assert info["enabled"] is True and info["path"] == path and info["tz"] == "Asia/Kolkata"
    r = client.get(path)  # calendar apps can't sign in: the secret address is the key
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert r.text.startswith("BEGIN:VCALENDAR\r\n") and r.text.endswith("END:VCALENDAR\r\n")
    assert "X-WR-TIMEZONE:Asia/Kolkata" in r.text and r.headers["cache-control"] == "no-store"


def test_the_feed_lists_rounds_deadlines_and_follow_ups_of_open_applications(client, monkeypatch):
    monkeypatch.setattr(C, "zone", lambda name: IST)
    h = register(client)
    day, a, _ = _schedule(client, h)
    text = unfold(client.get(_feed_path(client, h)).text)
    # 10:00 in India is 04:30 UTC; the cleared round keeps its custom title (escaped) and has no reminder.
    assert f"DTSTART:{day:%Y%m%d}T043000Z" in text and f"DTEND:{day:%Y%m%d}T053000Z" in text
    assert "SUMMARY:Apple — DSA round\r\n" in text
    assert "SUMMARY:Apple — Chat with the hiring manager\\, Delhi\\; on Zoom (cleared)" in text
    assert "DESCRIPTION:SDE Intern\\nHR round\\nOpen in Job Tracker: http://testserver/applications/" in text
    assert text.count("BEGIN:VALARM") == 1 and "TRIGGER:-PT60M" in text
    assert f"DTSTART;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}" in text and "SUMMARY:Deadline: Apple — SDE Intern" in text
    assert f"DTSTART;VALUE=DATE:{day + timedelta(days=5):%Y%m%d}" in text and "SUMMARY:Follow up: Apple — SDE Intern" in text
    assert "Gone Corp" not in text  # closed applications have no deadlines to keep
    assert f"URL:http://testserver/applications/{a['id']}" in text
    assert all(len(line.encode()) <= 75 for line in client.get(_feed_path(client, h)).text.split("\r\n"))


def test_without_time_zone_data_times_stay_as_entered(client, monkeypatch):
    monkeypatch.setattr(C, "zone", lambda name: None)
    h = register(client)
    day, _, _ = _schedule(client, h)
    assert f"DTSTART:{day:%Y%m%d}T100000\r\n" in client.get(_feed_path(client, h)).text  # floating: 10:00 wherever you are


def test_resetting_or_turning_off_stops_the_old_address(client):
    h = register(client)
    old = _feed_path(client, h)
    new = _feed_path(client, h)
    assert new != old and client.get(old).status_code == 404 and client.get(new).status_code == 200
    assert client.delete("/api/calendar", headers=h).json() == {"enabled": False, "path": None, "public_origin": None,
                                                                "private_origin": None, "tz": None}
    assert client.get(new).status_code == 404
    assert client.get("/api/calendar/short.ics").status_code == 404
    assert client.get("/api/calendar", headers={}).status_code == 401


def test_each_feed_shows_only_its_owners_schedule(client):
    me = register(client)
    _schedule(client, me)
    friend = register(client, email="friend@example.com")
    client.post("/api/applications", json={"company": "Friendly Inc", "role": "SDE", "deadline": str(date.today())}, headers=friend)
    mine, theirs = client.get(_feed_path(client, me)).text, client.get(_feed_path(client, friend)).text
    assert "Apple" in mine and "Friendly" not in mine and "Friendly" in theirs and "Apple" not in theirs


def test_an_unusable_time_zone_is_not_stored(client):
    h = register(client)
    client.post("/api/calendar", json={"tz": "Asia/Kolkata\nX-EVIL:1"}, headers=h)
    assert client.get("/api/calendar", headers=h).json()["tz"] is None


def test_lines_fold_at_75_bytes_without_splitting_characters():
    line = "SUMMARY:" + "Résumé review — कंपनी " * 12
    folded = ical.fold(line)
    assert all(len(part.encode()) <= 75 for part in folded.split("\r\n"))
    assert unfold(folded) == line
    assert ical.escape("a,b;c\\d\ne") == "a\\,b\\;c\\\\d\\ne"


def test_the_link_and_whether_it_is_public_come_from_tailscale(monkeypatch):
    import subprocess

    from app import public_link as PL

    class Done:
        stdout = '{"Web": {"laptop.tail1.ts.net:443": {}}, "AllowFunnel": {"laptop.tail1.ts.net:443": true}}'

    monkeypatch.setattr(PL, "_cache", (float("-inf"), (None, None)))
    monkeypatch.setattr(PL, "tailscale_exe", lambda: "tailscale")
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: Done())
    assert PL.link() == ("https://laptop.tail1.ts.net", "public") and PL.public_origin() == "https://laptop.tail1.ts.net"
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("gone")))
    assert PL.public_origin() == "https://laptop.tail1.ts.net"  # asked once per 10 minutes
    monkeypatch.setattr(PL, "_cache", (float("-inf"), (None, None)))
    assert PL.link() == (None, None) and PL.public_origin() is None
    # Serve without Funnel: the same address, for your Tailscale devices only
    assert PL.mode_from({"Web": {"laptop.tail1.ts.net:443": {}}}) == ("https://laptop.tail1.ts.net", "private")
    assert PL.mode_from({}) == (None, None)


def test_round_times_convert_with_real_time_zone_data_when_present():
    zone = C.zone("Asia/Kolkata")
    if zone is None:  # this computer has no time zone data (Windows gets it with psycopg's tzdata)
        return
    start = datetime(2026, 12, 12, 10, 0).replace(tzinfo=zone).astimezone(UTC)
    assert start == datetime(2026, 12, 12, 4, 30, tzinfo=UTC)
