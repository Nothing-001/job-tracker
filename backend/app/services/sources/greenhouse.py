"""Greenhouse job boards (boards-api.greenhouse.io)."""

import html as htmllib

from ...textutil import html_to_text, parse_iso
from .base import BoardNotFound, RawPosting, _json, _title
from .polite import client


# ------------------------------------------------------------------ Greenhouse
def fetch_greenhouse(slug: str, company: str | None = None) -> list[RawPosting]:
    base = f"https://boards-api.greenhouse.io/v1/boards/{slug}"
    what = f"Greenhouse board '{slug}'"
    with client() as c:
        if not company:
            info = c.get(base)
            if info.status_code == 404:
                raise BoardNotFound(f"Greenhouse board '{slug}' not found (the company may have moved to another careers site).")
            company = (info.json().get("name") if info.status_code == 200 else None) or _title(slug)
        data = _json(c.get(f"{base}/jobs", params={"content": "true"}), what)
    out = []
    for j in data.get("jobs", []):
        text, _ = html_to_text(htmllib.unescape(j.get("content") or ""))
        out.append(
            RawPosting(
                source=f"greenhouse:{slug}",
                external_id=str(j.get("id")),
                url=j.get("absolute_url"),
                title=j.get("title") or "",
                company=j.get("company_name") or company,
                location=(j.get("location") or {}).get("name"),
                description=text,
                posted_at=parse_iso(j.get("first_published") or j.get("updated_at")),
            )
        )
    return out


