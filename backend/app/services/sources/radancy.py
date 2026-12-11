"""Radancy (TalentBrew) careers sites, such as careers.arm.com and careers.synopsys.com, read from their sitemap.

Their robots.txt keeps automated tools off the search pages only, and the sitemap lists every open job with its city
in the link (/job/bengaluru/senior-engineer/33099/104468020960), so one request lists the whole board and jobs in
other countries drop out before any job page is opened. A job's own page carries its details as schema.org
JobPosting data, the block Google for Jobs reads: the exact title, where, when it was posted, the description and,
sometimes, the date applications close (validThrough).
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from .base import BoardNotFound, DiscoveryError, RawPosting, SearchTerms, _join, _text, _title, is_indian
from .polite import _send, client

RADANCY_HOSTS = {"careers.arm.com": "Arm", "careers.synopsys.com": "Synopsys"}  # links to these are read this way
_HOST = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
_JOB = re.compile(r"^/job/([a-z0-9-]+)/([a-z0-9-]+)/(\d+)/(\d+)/?$")
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_LD = re.compile(r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.S | re.I)
MAX_SUBMAPS = 8  # a sitemap index's parts read at most
PAGE_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}
_XML_HEADERS = {"Accept": "application/xml,text/xml;q=0.9,*/*;q=0.8"}
SMALL_WORDS = {"and", "of", "for", "the", "to", "in", "on", "at", "a", "an"}


def radancy_host(key: str) -> str:
    host = re.sub(r"^https?://", "", key.strip().lower()).split("/")[0]
    if not _HOST.match(host):
        raise ValueError(f"'{key}' isn't a careers site address (like careers.arm.com).")
    return host


def _words(slug: str) -> str:
    out = []
    for i, w in enumerate(slug.split("-")):
        out.append(w if i and w in SMALL_WORDS else (w.upper() if len(w) <= 3 and not w.isalpha() else w.capitalize()))
    return re.sub(r"\bR And D\b", "R&D", re.sub(r"\bR and D\b", "R&D", " ".join(out)))


def _locs(c, url: str, what: str) -> tuple[str, list[str]]:
    r = _send(c, "GET", url, headers=_XML_HEADERS)
    if r.status_code == 404:
        raise BoardNotFound(f"{what}: its sitemap wasn't found (the site may have moved).")
    if r.status_code >= 300:
        raise DiscoveryError(f"{what}: its sitemap returned {r.status_code}.")
    return r.text, _LOC.findall(r.text)


def sitemap_jobs(host: str, what: str) -> list[str]:
    """Every job link the site's sitemap lists (following a sitemap index one level down)."""
    with client() as c:
        xml, locs = _locs(c, f"https://{host}/sitemap.xml", what)
        if "<sitemapindex" in xml[:2000]:
            parts = [u for u in locs if urlsplit(u).hostname == host][:MAX_SUBMAPS]
            locs = [u for part in parts for u in _locs(c, part, what)[1]]
    return [u for u in locs if urlsplit(u).hostname == host and _JOB.match(urlsplit(u).path)]


def job_posting_ld(html: str) -> dict | None:
    """The schema.org JobPosting block of a job page, if it has one."""
    for block in _LD.findall(html or ""):
        try:
            data: Any = json.loads(block.strip(), strict=False)
        except ValueError:
            continue
        items = data if isinstance(data, list) else (data.get("@graph") or [data]) if isinstance(data, dict) else []
        for item in items:
            kind = item.get("@type") if isinstance(item, dict) else None
            if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                return item
    return None


def ld_location(info: dict) -> str | None:
    places = info.get("jobLocation") or []
    out = []
    for place in places if isinstance(places, list) else [places]:
        addr = (place or {}).get("address") if isinstance(place, dict) else None
        if isinstance(addr, dict):
            country = addr.get("addressCountry")
            country = country.get("name") if isinstance(country, dict) else country
            out.append(_join([addr.get("addressLocality"), addr.get("addressRegion"), country]))
    return _join(out, "; ") or None


def ld_date(value: Any) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return (d.astimezone(UTC) if d.tzinfo else d.replace(tzinfo=UTC)).replace(tzinfo=None)


def _details_for(url: str) -> Callable[[], dict]:
    def run() -> dict:
        with client() as c:
            r = _send(c, "GET", url, headers=PAGE_HEADERS)
        if r.status_code >= 300:
            return {}
        info = job_posting_ld(r.text) or {}
        return {
            "title": _text(info.get("title")) or None,
            "description": _text(info.get("description")),
            "location": ld_location(info),
            "posted_at": ld_date(info.get("datePosted")),
        }

    return run


def fetch_radancy(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    host = radancy_host(key)
    name = company or RADANCY_HOSTS.get(host) or _title(host.split(".")[-2])
    what = f"{name} careers"
    out = []
    for url in sitemap_jobs(host, what):
        city, slug, _org, job_id = _JOB.match(urlsplit(url).path).groups()  # type: ignore[union-attr]
        where = _words(city)
        out.append(
            RawPosting(
                source=f"radancy:{host}"[:60],
                title=_words(slug),
                company=name,
                location=where,
                url=url,
                external_id=job_id,
                india_checked=is_indian(where),
                details=_details_for(url),
            )
        )
    if not out:
        raise DiscoveryError(f"{what}: its sitemap listed no jobs.")
    return out
