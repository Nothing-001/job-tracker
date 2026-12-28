"""Radancy (TalentBrew) careers sites, such as careers.arm.com and careers.synopsys.com, read from their sitemap.

Their robots.txt keeps automated tools off the search pages only, and the sitemap lists every open job with its city
in the link (/job/bengaluru/senior-engineer/33099/104468020960), so one request lists the whole board and jobs in
other countries drop out before any job page is opened. A job's own page carries its details as schema.org
JobPosting data, the block Google for Jobs reads: the exact title, where, when it was posted, the description and,
sometimes, the date applications close (validThrough).
"""

import json
import re
from functools import partial
from typing import Any
from urllib.parse import urlsplit

import httpx

from ...textutil import parse_iso
from .base import (
    PAGE_HEADERS,
    XML_HEADERS,
    DiscoveryError,
    RawPosting,
    _join,
    _ok,
    _text,
    _title,
    is_indian,
    site_host,
)
from .polite import client

RADANCY_HOSTS = {"careers.arm.com": "Arm", "careers.synopsys.com": "Synopsys"}  # links to these are read this way
_JOB = re.compile(r"^/job/([a-z0-9-]+)/([a-z0-9-]+)/(\d+)/(\d+)/?$")
_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
_LD = re.compile(r"<script[^>]*type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>", re.S | re.I)
MAX_SUBMAPS = 8  # a sitemap index's parts read at most
SMALL_WORDS = {"and", "of", "for", "the", "to", "in", "on", "at", "a", "an"}


def _words(slug: str) -> str:
    out = []
    for i, w in enumerate(slug.split("-")):
        out.append(w if i and w in SMALL_WORDS else (w.upper() if len(w) <= 3 and not w.isalpha() else w.capitalize()))
    return re.sub(r"\bR and D\b", "R&D", " ".join(out))


def _locs(c: httpx.Client, url: str, what: str) -> tuple[str, list[str]]:
    xml = _ok(c.get(url, headers=XML_HEADERS), f"{what} sitemap").text
    return xml, _LOC.findall(xml)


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


def radancy_details(url: str) -> dict:
    with client() as c:
        r = c.get(url, headers=PAGE_HEADERS)
    return ld_details(r.text) if r.status_code < 300 else {}


def ld_details(html: str) -> dict:
    """What a job's page says about it in that block."""
    info = job_posting_ld(html) or {}
    return {
        "title": _text(info.get("title")) or None,
        "description": _text(info.get("description")),
        "location": ld_location(info),
        "posted_at": parse_iso(info.get("datePosted")),
    }


def fetch_radancy(key: str, company: str | None = None) -> list[RawPosting]:
    host = site_host(key)
    name = company or RADANCY_HOSTS.get(host) or _title(host.split(".")[-2])
    out = []
    for url in sitemap_jobs(host, f"{name} careers"):
        city, slug, _org, job_id = _JOB.match(urlsplit(url).path).groups()  # type: ignore[union-attr]
        where = _words(city)
        out.append(
            RawPosting(
                source=f"radancy:{host}",
                title=_words(slug),
                company=name,
                location=where,
                url=url,
                external_id=job_id,
                india_checked=is_indian(where),
                details=partial(radancy_details, url),
            )
        )
    if not out:
        raise DiscoveryError(f"{name} careers: its sitemap listed no jobs.")
    return out
