"""SmartRecruiters company job lists (api.smartrecruiters.com)."""

from functools import partial
from typing import Any

import httpx

from ...textutil import parse_iso
from .base import RawPosting, SearchTerms, _join, _json, _texts, _title, _with
from .polite import client, get_json

PAGE = 100


def fetch_smartrecruiters(cid: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    base, what = f"https://api.smartrecruiters.com/v1/companies/{cid}/postings", f"SmartRecruiters '{cid}'"
    india = terms.india if terms else True
    found: dict[str, dict] = {}

    def read(c: httpx.Client, query: str | None, pages: int) -> int:
        """Up to this many pages of a search; returns how many jobs it has in all."""
        total = 0
        for n in range(pages):
            params: dict[str, Any] = {"limit": PAGE, "offset": n * PAGE}
            if india:
                params["country"] = "in"
            if query:
                params["q"] = query
            data = _json(c.get(base, params=params), what)
            total, items = int(data.get("totalFound") or 0), data.get("content") or []
            for p in items:
                if p.get("id"):
                    found.setdefault(str(p["id"]), p)
            if len(items) < PAGE or (n + 1) * PAGE >= total:
                break
        return total

    with client() as c:
        if read(c, None, 3) > 3 * PAGE and terms:  # a big employer: search for your roles instead of reading everything
            for q in terms.queries[:4]:
                read(c, q, 1)
    out = []
    for pid, p in found.items():
        loc = p.get("location") or {}
        country = (loc.get("country") or "").lower()
        where = _join((loc.get("fullLocation") or "").split(",")) or _join(  # it says "Hyderabad, , India" when there's no state
            [loc.get("city"), loc.get("region"), "India" if country == "in" else country.upper()])
        out.append(
            RawPosting(
                source=f"smartrecruiters:{cid}",
                external_id=pid,
                url=f"https://jobs.smartrecruiters.com/{cid}/{pid}",
                title=p.get("name") or "",
                company=company or (p.get("company") or {}).get("name") or _title(cid),
                location=_with(where, "Remote" if loc.get("remote") else None) or None,
                posted_at=parse_iso(p.get("releasedDate")),
                india_checked=india and country == "in",
                details=partial(smartrecruiters_details, f"{base}/{pid}", what),
            )
        )
    return out


def smartrecruiters_details(url: str, what: str) -> dict:
    sections = (get_json(url, what).get("jobAd") or {}).get("sections") or {}
    return {"description": _texts((s or {}).get("text") for s in sections.values())}
