"""Recruitee job boards (<company>.recruitee.com/api/offers): every published opening, with locations and pay."""

from ...textutil import parse_iso
from ..pay import make_pay, period_from
from .base import RawPosting, _join, _text, _title, _with
from .polite import get_json


def fetch_recruitee(slug: str, company: str | None = None) -> list[RawPosting]:
    out = []
    for o in get_json(f"https://{slug}.recruitee.com/api/offers/", f"Recruitee board '{slug}'").get("offers") or []:
        if o.get("status") not in (None, "published"):
            continue
        places = [_join([loc.get("city") or loc.get("name"), loc.get("country")]) for loc in o.get("locations") or []]
        salary = o.get("salary") or {}
        posted = o.get("published_at") or o.get("created_at") or ""  # like "2026-12-15 10:26:39 UTC"
        out.append(
            RawPosting(
                source=f"recruitee:{slug}",
                external_id=str(o.get("id") or o.get("slug") or ""),
                url=o.get("careers_url") or o.get("careers_apply_url"),
                title=o.get("title") or "",
                company=company or o.get("company_name") or _title(slug),
                location=_with(_join(places or [o.get("location")], "; "), "Remote" if o.get("remote") else None) or None,
                description=_text(o.get("description")) + ("\n\n" + _text(o.get("requirements")) if o.get("requirements") else ""),
                posted_at=parse_iso(posted.replace(" UTC", "+00:00").replace(" ", "T", 1)),
                pay=make_pay(salary.get("min"), salary.get("max"), salary.get("currency"), period_from(salary.get("period")),
                             note="Stated in the posting (Recruitee)"),
            )
        )
    return out
