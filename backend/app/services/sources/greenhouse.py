"""Greenhouse job boards (boards-api.greenhouse.io)."""

import html as htmllib

from ...textutil import html_to_text, parse_iso
from .base import RawPosting, _json, _title
from .polite import client


def fetch_greenhouse(slug: str, company: str | None = None) -> list[RawPosting]:
    base = f"https://boards-api.greenhouse.io/v1/boards/{slug}"
    with client() as c:
        if not company:
            info = c.get(base)
            company = info.json().get("name") if info.status_code == 200 else None
        data = _json(c.get(f"{base}/jobs", params={"content": "true"}), f"Greenhouse board '{slug}'")
    return [
        RawPosting(
            source=f"greenhouse:{slug}",
            external_id=str(j.get("id")),
            url=j.get("absolute_url"),
            title=j.get("title") or "",
            company=j.get("company_name") or company or _title(slug),
            location=(j.get("location") or {}).get("name"),
            description=html_to_text(htmllib.unescape(j.get("content") or ""))[0],
            posted_at=parse_iso(j.get("first_published") or j.get("updated_at")),
        )
        for j in data.get("jobs", [])
    ]
