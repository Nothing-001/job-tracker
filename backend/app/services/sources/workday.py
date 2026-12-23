"""Workday careers sites (*.myworkdayjobs.com), the system behind many large employers."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from urllib.parse import urlsplit

import httpx

from .base import RawPosting, RobotsDisallowed, SearchTerms, _join, _json, _text, _title, _with, is_indian
from .polite import _save_facet, _saved_facet, _with_facet, client, get_json, robots_rules

_WD_HOST = re.compile(r"^[a-z0-9-]+\.wd\d{1,3}\.myworkdayjobs\.com$")
_WD_SITE_HOST = re.compile(r"^wd\d{1,3}\.myworkdaysite\.com$")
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


def _india_facet(facets: list) -> dict[str, list[str]]:
    """The facet that limits a Workday search to India ({} when there's none). Tenants name and nest these differently."""
    exact: list[tuple[int, str, str]] = []
    cities: dict[str, list[str]] = {}

    def walk(param: str, values: list) -> None:
        for v in values:
            if v.get("values"):
                walk(v.get("facetParameter") or param, v["values"])
                continue
            desc, vid = str(v.get("descriptor") or ""), v.get("id")
            if not vid or not desc or not param:
                continue
            if re.fullmatch(r"\s*(?:india|ind)(?:\s*\(in\))?\s*", desc, re.I):
                exact.append((0 if "country" in param.lower() else 1, param, str(vid)))
            elif is_indian(desc):
                cities.setdefault(param, []).append(str(vid))

    walk("", facets)
    if exact:
        _, param, vid = min(exact)
        return {param: [vid]}
    if cities:
        param = max(cities, key=lambda k: len(cities[k]))
        return {param: cities[param][:50]}
    return {}


def _posted(text: str | None) -> datetime | None:
    s = (text or "").lower()
    now = datetime.now(UTC).replace(tzinfo=None)
    if "today" in s:
        return now
    if "yesterday" in s:
        return now - timedelta(days=1)
    m = re.search(r"(\d+)\+?\s*days?", s)
    return now - timedelta(days=int(m.group(1))) if m else None


HEADERS = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}
PAGE = 20


class _Search:
    """One pass over a careers site: what its searches list, by job path."""

    def __init__(self, c: httpx.Client, site: WorkdaySite, what: str):
        self.c, self.site, self.what = c, site, what
        self.found: dict[str, dict] = {}

    def page(self, facets: dict, offset: int = 0, text: str = "") -> dict:
        body = {"appliedFacets": facets, "limit": PAGE, "offset": offset, "searchText": text}
        return _json(self.c.post(f"{self.site.api}/jobs", json=body, headers=HEADERS), self.what)

    def collect(self, facets: dict, text: str, limit: int) -> int:
        """Read up to `limit` jobs; returns how many the search has in all."""
        first = self.page(facets, 0, text)
        total = int(first.get("total") or 0)  # Workday reports the total on the first page only
        batch = first.get("jobPostings") or []
        offset = 0
        while True:
            for p in batch:
                if p.get("externalPath"):
                    self.found.setdefault(p["externalPath"], p)
            offset += PAGE
            if not batch or offset >= min(total, limit):
                return total
            batch = self.page(facets, offset, text).get("jobPostings") or []

    def india(self) -> tuple[dict, bool]:
        """The filter that limits this site to India ({} when it has none), and whether it was saved from before."""
        key = f"workday:{self.site.key}"
        if saved := _saved_facet(key):
            return saved, True
        facets = _india_facet(self.page({}).get("facets") or [])
        if facets:
            _save_facet(key, facets)
        return facets, False


def fetch_workday(key: str, company: str | None = None, terms: SearchTerms | None = None, max_jobs: int = 120) -> list[RawPosting]:
    site = workday_site(key)
    name = company or _title(site.tenant)
    what = f"{name} careers (Workday)"
    # Workday's robots.txt allows or disallows each careers site by its page path (e.g. "Disallow: /HARMAN/");
    # the search API lives under /wday/cxs/, so check the site itself too.
    if not robots_rules(site.host).allowed(site.page_path, ignore_case=True):
        raise RobotsDisallowed(site.host, f"{name}'s careers site")
    with client() as c:
        search = _Search(c, site, what)
        facets: dict = {}
        was_saved, text = False, ""
        if terms is None or terms.india:
            facets, was_saved = search.india()
            text = "" if facets else "India"  # no filter for it: search for the word
        total = _with_facet(f"workday:{site.key}", was_saved, lambda: search.collect(facets, text, max_jobs))
        if total > max_jobs and terms:  # a big employer: search for your roles as well
            for q in terms.queries[:4]:
                search.collect(facets, q, 40)
    return [_posting(site, name, what, path, p, india_checked=bool(facets)) for path, p in search.found.items()]


def _posting(site: WorkdaySite, name: str, what: str, path: str, p: dict, india_checked: bool) -> RawPosting:
    location = p.get("locationsText") or ""
    if re.fullmatch(r"\d+\s+locations?", location.strip(), re.I):
        location = ""  # "3 Locations": the details call fills in the real list
    return RawPosting(
        source=f"workday:{site.key}",
        external_id=(p.get("bulletFields") or [None])[0] or path,
        url=site.job_url(path),
        title=p.get("title") or "",
        company=name,
        location=location or None,
        posted_at=_posted(p.get("postedOn")),
        india_checked=india_checked,
        details=partial(workday_details, site, what, path),
    )


def workday_details(site: WorkdaySite, what: str, path: str) -> dict:
    info = get_json(f"{site.api}{path}", what, headers=HEADERS).get("jobPostingInfo") or {}
    location = _join([info.get("location"), *(info.get("additionalLocations") or [])], "; ")
    location = _with(location, (info.get("country") or {}).get("descriptor"))
    return {"description": _text(info.get("jobDescription")), "location": location or None}


def find_workday(key: str, company: str, title: str) -> list[RawPosting]:
    """What the site's own search returns for a job's title, with the India filter the last check found, if any."""
    site, what = workday_site(key), f"{company} careers (Workday)"
    with client() as c:
        jobs = _Search(c, site, what).page(_saved_facet(f"workday:{site.key}") or {}, text=title).get("jobPostings") or []
    return [_posting(site, company, what, p["externalPath"], p, india_checked=False) for p in jobs if p.get("externalPath")]
