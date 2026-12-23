"""Eightfold careers sites (Microsoft's, among others)."""

from functools import partial
from typing import Any

import httpx

from .base import (
    HOST,
    DiscoveryError,
    PartialResults,
    RawPosting,
    SearchTerms,
    _epoch,
    _join,
    _json,
    _text,
    _title,
    is_indian,
)
from .polite import client, get_json

EIGHTFOLD_HOSTS = {
    "microsoft.com": "apply.careers.microsoft.com", "qualcomm.com": "careers.qualcomm.com",
    "infineon.com": "jobs.infineon.com", "ericsson.com": "jobs.ericsson.com",
}


def eightfold_host(domain: str) -> str:
    if not HOST.match(domain):
        raise ValueError(f"'{domain}' isn't a company domain.")
    return EIGHTFOLD_HOSTS.get(domain) or f"{domain.split('.', maxsplit=1)[0]}.eightfold.ai"


def fetch_eightfold(domain: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    queries = (terms.queries[:4] if terms else []) or [""]
    india = terms.india if terms else True
    try:
        return _Site(domain, company, india).read(queries)
    except _NotSwitchedOn:
        return _OlderSite(domain, company, india).read(queries)


def find_eightfold(domain: str, company: str, title: str) -> list[RawPosting]:
    """What the site's own search returns for a job's title. The older API has no title search."""
    site = _Site(domain, company, india=False)
    with client() as c:
        jobs = site._search(c, title, 0).get("positions") or []
    return [site._posting(str(p["id"]), p) for p in jobs if p.get("id")]


def eightfold_details(domain: str, what: str, pid: str) -> dict:
    d = get_json(f"https://{eightfold_host(domain)}/api/pcsx/position_details", what,
                 params={"position_id": pid, "domain": domain, "hl": "en"}).get("data") or {}
    return {"description": _text(d.get("jobDescription") or d.get("job_description"))}


class _NotSwitchedOn(DiscoveryError):
    """The site doesn't answer the newer search API."""


class _Site:
    """One careers site, read through Eightfold's newer search API."""

    PAGES = 5  # per search

    def __init__(self, domain: str, company: str | None, india: bool):
        self.domain, self.host, self.india = domain, eightfold_host(domain), india
        self.company = company or _title(domain.split(".", maxsplit=1)[0])
        self.what = f"{self.company} careers"

    def read(self, queries: list[str]) -> list[RawPosting]:
        with client() as c:
            found, stopped = self._list(c, queries)
        out = [self._posting(pid, p) for pid, p in found.items()]
        if stopped:
            raise PartialResults(
                f"{self.what}: {stopped} part-way, so this check kept the {len(out)} openings listed before that. The "
                "rest are read on the next check.",
                out,
            )
        return out

    def _list(self, c: httpx.Client, queries: list[str]) -> tuple[dict[str, dict], str | None]:
        """What the searches list, by job id, and why listing stopped part-way, if it did."""
        found: dict[str, dict] = {}
        for q in queries:
            start = 0
            for _ in range(self.PAGES):
                try:
                    page = self._search(c, q, start)
                except DiscoveryError as e:
                    if not found:
                        raise
                    return found, "was rate-limited" if "rate-limited" in str(e) else "stopped answering"
                positions = page.get("positions") or []
                for p in positions:
                    if p.get("id"):
                        found.setdefault(str(p["id"]), p)
                start += len(positions)
                if not positions or start >= int(page.get("count") or 0):
                    break
        return found, None

    # -------------------------------------------------------------- what differs between the two APIs
    def _search(self, c: httpx.Client, query: str, start: int) -> dict:
        """One page: {positions, count}."""
        params: dict[str, Any] = {"domain": self.domain, "query": query, "start": start}
        if self.india:
            params["location"] = "India"
        r = c.get(f"https://{self.host}/api/pcsx/search", params=params)
        if r.status_code == 403 and "not enabled" in r.text.lower():
            raise _NotSwitchedOn(f"{self.what}: access refused (403).")
        return _json(r, self.what).get("data") or {}

    def _details(self, pid: str) -> dict:
        return eightfold_details(self.domain, self.what, pid)

    def _posting(self, pid: str, p: dict) -> RawPosting:
        path = p.get("positionUrl") or f"/careers/job/{pid}"
        return self._raw(pid, p.get("displayJobId"), p.get("name"), p.get("locations") or p.get("standardizedLocations") or [],
                         f"https://{self.host}{path}" if path.startswith("/") else path, p.get("postedTs") or p.get("creationTs"))

    def _raw(self, pid: str, shown_id: Any, title: str | None, places: Any, url: str, posted: Any) -> RawPosting:
        location = _join(places if isinstance(places, list) else [str(places)], "; ")
        return RawPosting(
            source=f"eightfold:{self.domain}",
            external_id=str(shown_id or pid),
            url=url,
            title=title or "",
            company=self.company,
            location=location or None,
            posted_at=_epoch(posted),
            india_checked=self.india and is_indian(location),
            details=partial(self._details, pid),
        )


class _OlderSite(_Site):
    """Careers sites that haven't switched on the newer search API (STMicroelectronics', for one) still answer the
    older one, which the careers page itself uses: 10 openings a page, descriptions fetched one by one."""

    PAGE = 10

    def _search(self, c: httpx.Client, query: str, start: int) -> dict:
        params: dict[str, Any] = {"domain": self.domain, "start": start, "num": self.PAGE, "sort_by": "timestamp"}
        if query:
            params["query"] = query
        if self.india:
            params["location"] = "India"
        return _json(c.get(f"https://{self.host}/api/apply/v2/jobs", params=params), self.what)

    def _details(self, pid: str) -> dict:
        d = get_json(f"https://{self.host}/api/apply/v2/jobs/{pid}", self.what, params={"domain": self.domain})
        return {"description": _text(d.get("job_description"))}

    def _posting(self, pid: str, p: dict) -> RawPosting:
        url = p.get("canonicalPositionUrl") or ""
        return self._raw(pid, p.get("display_job_id"), p.get("name") or p.get("posting_name"), p.get("locations") or [p.get("location")],
                         url if url.startswith(f"https://{self.host}/") else f"https://{self.host}/careers/job/{pid}", p.get("t_create"))
