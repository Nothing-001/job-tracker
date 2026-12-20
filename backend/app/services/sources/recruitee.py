"""Recruitee job boards (<company>.recruitee.com/api/offers): every published opening, with locations and pay."""

from datetime import datetime
from typing import Any

from ...textutil import parse_iso
from ..pay import Pay, make_pay, period_from
from .base import RawPosting, _join, _json, _text, _title
from .polite import client


def fetch_recruitee(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        data = _json(c.get(f"https://{slug}.recruitee.com/api/offers/"), f"Recruitee board '{slug}'")
    out = []
    for o in data.get("offers") or []:
        if o.get("status") not in (None, "published"):
            continue
        places = [_join([loc.get("city") or loc.get("name"), loc.get("country")]) for loc in o.get("locations") or []]
        loc = _join([*places] or [o.get("location")], "; ")
        if o.get("remote") and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        out.append(
            RawPosting(
                source=f"recruitee:{slug}",
                external_id=str(o.get("id") or o.get("slug") or ""),
                url=o.get("careers_url") or o.get("careers_apply_url"),
                title=o.get("title") or "",
                company=company or o.get("company_name") or _title(slug),
                location=loc or None,
                description=_text(o.get("description")) + ("\n\n" + _text(o.get("requirements")) if o.get("requirements") else ""),
                posted_at=_date(o.get("published_at") or o.get("created_at")),
                pay=_pay(o.get("salary")),
            )
        )
    return out


def _date(value: str | None) -> datetime | None:
    """Recruitee writes '2026-12-15 10:26:39 UTC'."""
    return parse_iso(value.replace(" UTC", "+00:00").replace(" ", "T", 1)) if value else None


def _pay(salary: Any) -> Pay | None:
    if not isinstance(salary, dict):
        return None
    return make_pay(salary.get("min"), salary.get("max"), salary.get("currency"), period_from(salary.get("period")),
                    note="Stated in the posting (Recruitee)")
