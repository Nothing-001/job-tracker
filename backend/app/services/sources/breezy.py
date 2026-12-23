"""Breezy HR boards (<company>.breezy.hr/json): every published opening. The feed has no descriptions; the
pay line, when the company shows one, is read like any stated salary."""

from ...textutil import parse_iso
from ..pay import parse_pay
from .base import RawPosting, _join, _title
from .polite import get_json


def _place(loc: dict | None) -> str:
    loc = loc or {}
    country = loc.get("country")
    place = _join([loc.get("city") or loc.get("name"), country.get("name") if isinstance(country, dict) else country])
    return _join([place, "Remote" if loc.get("is_remote") else None])


def fetch_breezy(slug: str, company: str | None = None) -> list[RawPosting]:
    return [
        RawPosting(
            source=f"breezy:{slug}",
            external_id=str(j.get("id") or ""),
            url=j.get("url"),
            title=j.get("name") or "",
            company=company or (j.get("company") or {}).get("name") or _title(slug),
            location=_join(map(_place, j.get("locations") or [j.get("location")]), "; ") or None,
            posted_at=parse_iso(j.get("published_date")),
            pay=parse_pay(j.get("salary"), assume_pay=True),
        )
        for j in get_json(f"https://{slug}.breezy.hr/json", f"Breezy board '{slug}'")
    ]
