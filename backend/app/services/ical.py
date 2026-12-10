"""Calendar files (iCalendar, RFC 5545) that Google Calendar, Apple Calendar and Outlook can subscribe to."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone

CRLF = "\r\n"


@dataclass
class Event:
    uid: str
    summary: str
    # A date for an all-day event; a time zone-aware datetime for a set time; a naive datetime for a "floating"
    # time, which calendars show at that clock time wherever you are.
    start: date | datetime
    end: date | datetime
    description: str = ""
    url: str | None = None
    alarm_minutes: int | None = None  # a reminder this many minutes before


def escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n"))


def fold(line: str) -> str:
    """Lines over 75 bytes continue on the next line after a space, never splitting a character."""
    parts, cur, size = [], [], 0
    for ch in line:
        n = len(ch.encode())
        if size + n > 75:
            parts.append("".join(cur))
            cur, size = [" "], 1
        cur.append(ch)
        size += n
    parts.append("".join(cur))
    return CRLF.join(parts)


def _stamp(name: str, value: date | datetime) -> str:
    if not isinstance(value, datetime):
        return f"{name};VALUE=DATE:{value:%Y%m%d}"
    if value.tzinfo is None:
        return f"{name}:{value:%Y%m%dT%H%M%S}"
    return f"{name}:{value.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}"


def calendar(events: list[Event], name: str, description: str = "", tz_name: str | None = None,
             now: datetime | None = None) -> str:
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Job Tracker//Calendar//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{escape(name)}",
    ]
    if description:
        lines.append(f"X-WR-CALDESC:{escape(description)}")
    if tz_name:
        lines.append(f"X-WR-TIMEZONE:{tz_name}")
    # How often to check for changes (Google decides for itself, usually every few hours).
    lines += ["REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for e in events:
        lines += ["BEGIN:VEVENT", f"UID:{e.uid}", f"DTSTAMP:{stamp}", _stamp("DTSTART", e.start), _stamp("DTEND", e.end),
                  f"SUMMARY:{escape(e.summary)}"]
        if e.description:
            lines.append(f"DESCRIPTION:{escape(e.description)}")
        if e.url:
            lines.append(f"URL:{e.url}")
        if not isinstance(e.start, datetime):
            lines.append("TRANSP:TRANSPARENT")  # an all-day reminder, not a busy day
        if e.alarm_minutes:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{escape(e.summary)}",
                      f"TRIGGER:-PT{e.alarm_minutes}M", "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "".join(fold(line) + CRLF for line in lines)
