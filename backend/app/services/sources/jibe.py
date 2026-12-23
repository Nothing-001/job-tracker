"""Jibe careers sites (AMD and others): their job search answers at /api/jobs on the careers address itself, ten jobs a
page, with the full description included."""

from datetime import datetime
from functools import partial
from typing import Any

from ...textutil import parse_iso
from .base import RawPosting, SearchTerms, _dated, _join, _json, _texts, _title, site_host
from .polite import client

MAX_PAGES = 12
OTHER_PATHS = {"careers.se.com": "/jobs"}  # where a site lists its jobs, when it isn't AMD's /careers-home/jobs


def jibe_page(host: str) -> str:
    return f"https://{host}{OTHER_PATHS.get(host, '/careers-home/jobs')}"


def _posted(d: dict) -> datetime | None:
    """AMD's site gives ISO dates; Schneider Electric's gives "December 7, 2026"."""
    dates = (d.get("posted_date"), d.get("create_date"))
    return next((got for x in dates if (got := parse_iso(x) or _dated(x, "%B %d, %Y"))), None)


def _url(host: str, slug: str, d: dict) -> str:
    """The job page: the site's own link when it gives one (Schneider Electric's /jobs/<id>), else AMD's layout."""
    canonical = (d.get("meta_data") or {}).get("canonical_url") or ""
    return canonical if canonical.startswith(f"https://{host}/") else f"{jibe_page(host)}/{slug}?lang=en-us"


def fetch_jibe(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    host = site_host(key)
    name = company or _title(host.split(".")[-2])
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    with client() as c:
        for page in range(1, MAX_PAGES + 1):
            params: dict[str, Any] = {"page": page, "sortBy": "posted_date", "descending": "true", "internal": "false"}
            if india:
                params["location"] = "India"
            data = _json(c.get(f"https://{host}/api/jobs", params=params), f"{name} careers")
            jobs = data.get("jobs") or []
            for d in (j.get("data") or {} for j in jobs):
                if slug := d.get("slug") or d.get("req_id"):
                    found.setdefault(str(slug), d)
            if not jobs or len(found) >= int(data.get("totalCount") or data.get("count") or 0):
                break
    return [
        RawPosting(
            source=f"jibe:{host}",
            external_id=str(d.get("req_id") or slug),
            url=_url(host, slug, d),
            title=d.get("title") or "",
            company=name,
            location=d.get("full_location") or _join([d.get("city"), d.get("state"), d.get("country")]) or None,
            description=partial(_texts, [d.get(k) for k in ("description", "responsibilities", "qualifications")]),
            posted_at=_posted(d),
            india_checked=india and (d.get("country") or "").strip().lower() == "india",
        )
        for slug, d in found.items()
    ]
