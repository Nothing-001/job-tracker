"""The time as the database keeps it: UTC, without a time zone attached (the website shows it in yours)."""

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)
