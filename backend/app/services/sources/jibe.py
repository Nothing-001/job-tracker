"""Jibe careers sites (AMD and others)."""

import re
from datetime import datetime
from typing import Any

from ...textutil import parse_iso
from .base import RawPosting, SearchTerms, _join, _json, _text, _title
from .polite import _send, client

# ------------------------------------------------------------------ Jibe careers sites (AMD and others)
# Sites built on Jibe serve their job search from /api/jobs on the careers address itself, ten jobs a page, with
# the full description included.
_JIBE_HOST = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")
JIBE_PAGES = 12
# Where each site lists its jobs, when it isn't AMD's /careers-home/jobs.
JIBE_JOBS_PATH = {"careers.se.com": "/jobs"}


def jibe_host(key: str) -> str:
    host = re.sub(r"^https?://", "", key.strip().lower()).split("/")[0]
    if not _JIBE_HOST.match(host):
        raise ValueError(f"'{key}' isn't a careers site address (like careers.amd.com).")
    return host


def _jibe_date(d: dict) -> datetime | None:
    """AMD's site gives ISO dates; Schneider Electric's gives "December 7, 2026"."""
    for key in ("posted_date", "create_date"):
        value = d.get(key)
        got = parse_iso(value)
        if got:
            return got
        if isinstance(value, str):
            try:
                return datetime.strptime(value.strip(), "%B %d, %Y")
            except ValueError:
                pass
    return None


def _jibe_url(host: str, slug: str, d: dict) -> str:
    """The job page: the site's own link when it gives one (Schneider Electric's /jobs/<id>), else AMD's layout."""
    canonical = str(((d.get("meta_data") or {}).get("canonical_url")) or "")
    if canonical.startswith(f"https://{host}/"):
        return canonical
    return f"https://{host}{JIBE_JOBS_PATH.get(host, '/careers-home/jobs')}/{slug}?lang=en-us"


def fetch_jibe(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    host = jibe_host(key)
    name = company or _title(host.split(".")[-2])
    what = f"{name} careers"
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    with client() as c:
        for page in range(1, JIBE_PAGES + 1):
            params: dict[str, Any] = {"page": page, "sortBy": "posted_date", "descending": "true", "internal": "false"}
            if india:
                params["location"] = "India"
            data = _json(_send(c, "GET", f"https://{host}/api/jobs", params=params), what)
            jobs = data.get("jobs") or []
            for j in jobs:
                d = (j or {}).get("data") or {}
                if d.get("slug") or d.get("req_id"):
                    found.setdefault(str(d.get("slug") or d.get("req_id")), d)
            if not jobs or len(found) >= int(data.get("totalCount") or data.get("count") or 0):
                break
    out = []
    for slug, d in found.items():
        loc = d.get("full_location") or _join([d.get("city"), d.get("state"), d.get("country")])
        desc = "\n\n".join(t for t in (_text(d.get(k)) for k in ("description", "responsibilities", "qualifications")) if t)
        out.append(
            RawPosting(
                source=f"jibe:{host}"[:60],
                external_id=str(d.get("req_id") or slug),
                url=_jibe_url(host, slug, d),
                title=d.get("title") or "",
                company=name,
                location=loc or None,
                description=desc or None,
                posted_at=_jibe_date(d),
                india_checked=india and (d.get("country") or "").strip().lower() == "india",
            )
        )
    return out


