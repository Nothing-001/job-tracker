"""Eightfold careers sites (Microsoft's, among others)."""

import re
from collections.abc import Callable
from typing import Any

from .base import (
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
from .polite import _send, client

# ------------------------------------------------------------------ Eightfold (Microsoft's careers site)
EIGHTFOLD_HOSTS = {
    "microsoft.com": "apply.careers.microsoft.com", "qualcomm.com": "careers.qualcomm.com",
    "infineon.com": "jobs.infineon.com", "ericsson.com": "jobs.ericsson.com",
}
_DOMAIN = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def eightfold_host(domain: str) -> str:
    if not _DOMAIN.match(domain):
        raise ValueError(f"'{domain}' isn't a company domain.")
    return EIGHTFOLD_HOSTS.get(domain) or f"{domain.split('.', maxsplit=1)[0]}.eightfold.ai"


def fetch_eightfold(domain: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    host = eightfold_host(domain)
    what = f"{company or _title(domain.split('.', maxsplit=1)[0])} careers"
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    stopped: str | None = None  # why paging stopped early, when it did
    older = False  # the site hasn't switched on the newer search API
    with client() as c:
        for q in (terms.queries[:4] if terms else [""]) or [""]:
            start = 0
            for _ in range(5):
                params: dict[str, Any] = {"domain": domain, "query": q, "start": start}
                if india:
                    params["location"] = "India"
                try:
                    r = _send(c, "GET", f"https://{host}/api/pcsx/search", params=params)
                    if r.status_code == 403 and not found and "not enabled" in r.text.lower():
                        older = True
                        break
                    data = _json(r, what)
                except DiscoveryError as e:
                    if not found:
                        raise
                    stopped = "was rate-limited" if "rate-limited" in str(e) else "stopped answering"
                    break
                d = data.get("data") or {}
                positions = d.get("positions") or []
                for p in positions:
                    if p.get("id"):
                        found.setdefault(str(p["id"]), p)
                start += len(positions)
                if not positions or start >= int(d.get("count") or 0):
                    break
            if stopped or older:
                break
    if older:
        return _fetch_eightfold_v2(host, domain, company, terms)

    def details_for(pid: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                r = _send(c, "GET", f"https://{host}/api/pcsx/position_details",
                          params={"position_id": pid, "domain": domain, "hl": "en"})
            if r.status_code != 200:
                return {}
            d = (r.json() or {}).get("data") or {}
            return {"description": _text(d.get("jobDescription") or d.get("job_description") or "")}

        return run

    out = []
    for pid, p in found.items():
        locs = p.get("locations") or p.get("standardizedLocations") or []
        loc = _join(locs if isinstance(locs, list) else [str(locs)], "; ")
        path = p.get("positionUrl") or f"/careers/job/{pid}"
        out.append(
            RawPosting(
                source=f"eightfold:{domain}",
                external_id=str(p.get("displayJobId") or pid),
                url=f"https://{host}{path}" if path.startswith("/") else path,
                title=p.get("name") or "",
                company=company or _title(domain.split(".", maxsplit=1)[0]),
                location=loc or None,
                posted_at=_epoch(p.get("postedTs") or p.get("creationTs")),
                india_checked=india and is_indian(loc),
                details=details_for(pid),
            )
        )
    if stopped:
        raise PartialResults(
            f"{what}: {stopped} part-way, so this check kept the {len(out)} openings listed before that. The rest are "
            "read on the next check.",
            out,
        )
    return out


EIGHTFOLD_V2_PAGE = 10


def _fetch_eightfold_v2(host: str, domain: str, company: str | None, terms: SearchTerms | None) -> list[RawPosting]:
    """Eightfold careers sites that haven't switched on the newer search API (STMicroelectronics', for one) still
    answer the older one, which the careers page itself uses: 10 openings a page, descriptions fetched one by one."""
    what = f"{company or _title(domain.split('.', maxsplit=1)[0])} careers"
    india = terms.india if terms else True
    found: dict[str, dict] = {}
    stopped: str | None = None
    with client() as c:
        for q in (terms.queries[:4] if terms else [""]) or [""]:
            start = 0
            for _ in range(5):
                params: dict[str, Any] = {"domain": domain, "start": start, "num": EIGHTFOLD_V2_PAGE,
                                          "sort_by": "timestamp"}
                if q:
                    params["query"] = q
                if india:
                    params["location"] = "India"
                try:
                    data = _json(_send(c, "GET", f"https://{host}/api/apply/v2/jobs", params=params), what)
                except DiscoveryError as e:
                    if not found:
                        raise
                    stopped = "was rate-limited" if "rate-limited" in str(e) else "stopped answering"
                    break
                positions = data.get("positions") or []
                for p in positions:
                    if p.get("id"):
                        found.setdefault(str(p["id"]), p)
                start += len(positions)
                if not positions or start >= int(data.get("count") or 0):
                    break
            if stopped:
                break

    def details_for(pid: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                r = _send(c, "GET", f"https://{host}/api/apply/v2/jobs/{pid}", params={"domain": domain})
            if r.status_code != 200:
                return {}
            return {"description": _text((r.json() or {}).get("job_description") or "")}

        return run

    out = []
    for pid, p in found.items():
        locs = p.get("locations") or [p.get("location")]
        loc = _join(locs if isinstance(locs, list) else [str(locs)], "; ")
        url = p.get("canonicalPositionUrl") or ""
        out.append(
            RawPosting(
                source=f"eightfold:{domain}",
                external_id=str(p.get("display_job_id") or pid),
                url=url if url.startswith(f"https://{host}/") else f"https://{host}/careers/job/{pid}",
                title=p.get("name") or p.get("posting_name") or "",
                company=company or _title(domain.split(".", maxsplit=1)[0]),
                location=loc or None,
                posted_at=_epoch(p.get("t_create")),
                india_checked=india and is_indian(loc),
                details=details_for(pid),
            )
        )
    if stopped:
        raise PartialResults(
            f"{what}: {stopped} part-way, so this check kept the {len(out)} openings listed before that. The rest are "
            "read on the next check.",
            out,
        )
    return out


