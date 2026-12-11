"""Workday careers sites (*.myworkdayjobs.com), the system behind many large employers."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx

from .base import DiscoveryError, RawPosting, RobotsDisallowed, SearchTerms, _join, _json, _text, _title, is_indian
from .polite import _WD_HOST, _WD_SITE_HOST, _india_facets, _save_facet, _saved_facet, _send, client, robots_rules

# ------------------------------------------------------------------ Workday
_WD_NAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")


@dataclass(frozen=True)
class WorkdaySite:
    host: str
    tenant: str
    site: str

    @property
    def key(self) -> str:
        if _WD_HOST.match(self.host):
            return f"{self.host.removesuffix('.myworkdayjobs.com')}/{self.site}"
        return f"{self.host}/{self.tenant}/{self.site}"

    @property
    def api(self) -> str:
        return f"https://{self.host}/wday/cxs/{self.tenant}/{self.site}"

    @property
    def careers_url(self) -> str:
        if _WD_HOST.match(self.host):
            return f"https://{self.host}/{self.site}"
        return f"https://{self.host}/recruiting/{self.tenant}/{self.site}"

    @property
    def page_path(self) -> str:
        """The careers site's own path, which Workday robots.txt files allow or disallow per site."""
        return urlsplit(self.careers_url).path.rstrip("/") + "/"

    def job_url(self, external_path: str) -> str:
        return self.careers_url + external_path


def workday_site(key: str) -> WorkdaySite:
    """Accepts 'adobe.wd5/external_experienced', 'adobe.wd5.myworkdayjobs.com/en-US/external_experienced',
    or 'wd3.myworkdaysite.com/recruiting/<tenant>/<site>' (with or without https://)."""
    s = re.sub(r"^https?://", "", key.strip()).split("?")[0].split("#")[0].strip("/")
    host, _, path = s.partition("/")
    host = host.lower()
    if re.fullmatch(r"[a-z0-9-]+\.wd\d{1,3}", host):
        host += ".myworkdayjobs.com"
    parts = [p for p in path.split("/") if p and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}|[a-z]{2}", p)]
    if _WD_HOST.match(host) and parts and _WD_NAME.match(parts[0]):
        return WorkdaySite(host, host.split(".")[0], parts[0])
    if _WD_SITE_HOST.match(host):
        parts = [p for p in parts if p != "recruiting"]
        if len(parts) >= 2 and _WD_NAME.match(parts[0]) and _WD_NAME.match(parts[1]):
            return WorkdaySite(host, parts[0].lower(), parts[1])
    raise ValueError(f"'{key}' isn't a Workday careers link (…myworkdayjobs.com/<site>).")


def _workday_country_facet(facets: list) -> dict[str, list[str]] | None:
    """Find the facet that limits a Workday search to India. Tenants name and nest these differently."""
    exact: list[tuple[int, str, str]] = []
    cities: dict[str, list[str]] = {}

    def walk(param: str, values: list) -> None:
        for v in values or []:
            if not isinstance(v, dict):
                continue
            if isinstance(v.get("values"), list):
                walk(v.get("facetParameter") or param, v["values"])
                continue
            desc, vid = str(v.get("descriptor") or ""), v.get("id")
            if not vid or not desc or not param:
                continue
            if re.fullmatch(r"\s*(?:india|ind)(?:\s*\(in\))?\s*", desc, re.I):
                exact.append((0 if "country" in param.lower() else 1, param, str(vid)))
            elif is_indian(desc):
                cities.setdefault(param, []).append(str(vid))

    for f in facets or []:
        if isinstance(f, dict):
            walk(f.get("facetParameter") or "", f.get("values") or [])
    if exact:
        _, param, vid = min(exact)
        return {param: [vid]}
    if cities:
        param = max(cities, key=lambda k: len(cities[k]))
        return {param: cities[param][:50]}
    return None


def _workday_posted(text: str | None) -> datetime | None:
    s = (text or "").lower()
    now = datetime.now(UTC).replace(tzinfo=None)
    if "today" in s:
        return now
    if "yesterday" in s:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*days?", s)
    return now - timedelta(days=int(m.group(1))) if m else None


def fetch_workday(key: str, company: str | None = None, terms: SearchTerms | None = None, max_jobs: int = 120) -> list[RawPosting]:
    site = workday_site(key)
    name = company or _title(site.tenant)
    what = f"{name} careers (Workday)"
    india = terms.india if terms else True
    headers = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
    found: dict[str, dict] = {}

    def search(c: httpx.Client, facets: dict, offset: int, text: str = "") -> dict:
        body = {"appliedFacets": facets, "limit": 20, "offset": offset, "searchText": text}
        return _json(_send(c, "POST", f"{site.api}/jobs", json=body, headers=headers), what)

    def collect(c: httpx.Client, facets: dict, text: str, limit: int, first: dict | None = None) -> int:
        first = first or search(c, facets, 0, text)
        total = int(first.get("total") or 0)  # Workday reports the total on the first page only
        batch = first.get("jobPostings") or []
        offset = 0
        while True:
            for p in batch:
                if p.get("externalPath"):
                    found.setdefault(p["externalPath"], p)
            offset += 20
            if not batch or offset >= min(total, limit):
                return total
            batch = search(c, facets, offset, text).get("jobPostings") or []

    # Workday's robots.txt allows or disallows each careers site by its page path (e.g. "Disallow: /HARMAN/");
    # the search API lives under /wday/cxs/, so check the site itself too.
    if not robots_rules(site.host).allowed(site.page_path, ignore_case=True):
        raise RobotsDisallowed(site.host, f"{name}'s careers site")
    with client() as c:
        facets: dict = {}
        checked = False
        text = ""
        first: dict | None = None
        saved = _saved_facet(f"workday:{site.key}") if india else None
        if saved:
            facets, checked = saved, True
        else:
            first = search(c, {}, 0)
            if india:
                facets = _workday_country_facet(first.get("facets") or []) or {}
                checked = bool(facets)
                text = "" if facets else "India"
                if facets:
                    _save_facet(f"workday:{site.key}", facets)
        try:
            total = collect(c, facets, text, max_jobs, first if not (facets or text) else None)
        except DiscoveryError:
            _india_facets.pop(f"workday:{site.key}", None)  # a saved filter may be out of date: look it up next time
            raise
        if saved and total == 0:
            _india_facets.pop(f"workday:{site.key}", None)
        if total > max_jobs and terms:  # a big employer: search for your roles as well
            for q in terms.queries[:4]:
                collect(c, facets, q, 40)

    def details_for(path: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                d = _json(_send(c, "GET", f"{site.api}{path}", headers=headers), what)
            info = d.get("jobPostingInfo") or {}
            loc = _join([info.get("location"), *(info.get("additionalLocations") or [])], "; ")
            country = (info.get("country") or {}).get("descriptor")
            if country and country.lower() not in loc.lower():
                loc = _join([loc, country])
            return {"description": _text(info.get("jobDescription")), "location": loc or None}

        return run

    out = []
    for path, p in found.items():
        loc = p.get("locationsText") or ""
        if re.fullmatch(r"\d+\s+locations?", loc.strip(), re.I):
            loc = ""  # "3 Locations": the details call fills in the real list
        out.append(
            RawPosting(
                source=f"workday:{site.key}"[:60],
                external_id=(p.get("bulletFields") or [None])[0] or path,
                url=site.job_url(path),
                title=p.get("title") or "",
                company=name,
                location=loc or None,
                posted_at=_workday_posted(p.get("postedOn")),
                india_checked=checked,
                details=details_for(path),
            )
        )
    return out


