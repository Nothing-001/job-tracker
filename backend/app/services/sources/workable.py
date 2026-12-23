"""Workable careers pages (apply.workable.com)."""

from functools import partial

from ...textutil import parse_iso
from .base import RawPosting, _join, _text, _title, _with
from .polite import get_json


def fetch_workable(slug: str, company: str | None = None) -> list[RawPosting]:
    data = get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", f"Workable account '{slug}'",
                    params={"details": "true"})
    out = []
    for j in data.get("jobs", []):
        shown = [loc for loc in j.get("locations") or [] if not loc.get("hidden")]
        places = [_join([loc.get("city"), loc.get("region"), loc.get("country")]) for loc in shown]
        loc = _join(places or [_join([j.get("city"), j.get("state"), j.get("country")])], "; ")
        out.append(
            RawPosting(
                source=f"workable:{slug}",
                external_id=j.get("shortcode") or j.get("code"),
                url=j.get("shortlink") or j.get("url") or j.get("application_url"),
                title=j.get("title") or "",
                company=company or data.get("name") or _title(slug),
                location=_with(loc, "Remote" if j.get("telecommuting") else None) or None,
                description=partial(_text, j.get("description")),
                posted_at=parse_iso(j.get("published_on") or j.get("created_at")),
            )
        )
    return out
