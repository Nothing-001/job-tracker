"""Breezy HR boards (<company>.breezy.hr/json): every published opening. The feed has no descriptions; the
pay line, when the company shows one, is read like any stated salary."""

from typing import Any

from ...textutil import parse_iso
from ..pay import parse_pay
from .base import RawPosting, _join, _json, _title
from .polite import client


def _place(loc: Any) -> str:
    if not isinstance(loc, dict):
        return ""
    country = (loc.get("country") or {}).get("name") if isinstance(loc.get("country"), dict) else loc.get("country")
    place = _join([loc.get("city") or loc.get("name"), country])
    return _join([place, "Remote" if loc.get("is_remote") else None])


def fetch_breezy(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        data = _json(c.get(f"https://{slug}.breezy.hr/json"), f"Breezy board '{slug}'")
    out = []
    for j in data if isinstance(data, list) else []:
        locs = j.get("locations") or [j.get("location")]
        out.append(
            RawPosting(
                source=f"breezy:{slug}",
                external_id=str(j.get("id") or ""),
                url=j.get("url"),
                title=j.get("name") or "",
                company=company or (j.get("company") or {}).get("name") or _title(slug),
                location=_join((_place(x) for x in locs), "; ") or None,
                posted_at=parse_iso(j.get("published_date")),
                pay=parse_pay(j.get("salary"), assume_pay=True) if j.get("salary") else None,
            )
        )
    return out
