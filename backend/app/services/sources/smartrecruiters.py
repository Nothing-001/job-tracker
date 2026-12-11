"""SmartRecruiters company job lists (api.smartrecruiters.com)."""

from collections.abc import Callable
from typing import Any

import httpx

from ...textutil import parse_iso
from .base import RawPosting, SearchTerms, _join, _json, _text, _title
from .polite import client


# ------------------------------------------------------------------ SmartRecruiters
def fetch_smartrecruiters(cid: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    base = f"https://api.smartrecruiters.com/v1/companies/{cid}/postings"
    what = f"SmartRecruiters '{cid}'"
    india = terms.india if terms else True
    found: dict[str, dict] = {}

    def pages(c: httpx.Client, q: str | None, max_pages: int) -> int:
        total = 0
        for n in range(max_pages):
            params: dict[str, Any] = {"limit": 100, "offset": n * 100}
            if india:
                params["country"] = "in"
            if q:
                params["q"] = q
            data = _json(c.get(base, params=params), what)
            total = int(data.get("totalFound") or 0)
            items = data.get("content") or []
            for p in items:
                if p.get("id"):
                    found.setdefault(str(p["id"]), p)
            if len(items) < 100 or (n + 1) * 100 >= total:
                break
        return total

    with client() as c:
        total = pages(c, None, 3)
        if total > 300 and terms:  # a big employer: search for your roles instead of reading everything
            for q in terms.queries[:4]:
                pages(c, q, 1)

    def details_for(pid: str) -> Callable[[], dict]:
        def run() -> dict:
            with client() as c:
                d = _json(c.get(f"{base}/{pid}"), what)
            sections = ((d.get("jobAd") or {}).get("sections") or {}).values()
            text = "\n\n".join(_text((s or {}).get("text")) for s in sections if isinstance(s, dict))
            return {"description": text}

        return run

    out = []
    for pid, p in found.items():
        loc = p.get("location") or {}
        country = (loc.get("country") or "").lower()
        where = loc.get("fullLocation") or _join([loc.get("city"), loc.get("region"), "India" if country == "in" else country.upper()])
        if loc.get("remote") and "remote" not in where.lower():
            where = _join([where, "Remote"])
        out.append(
            RawPosting(
                source=f"smartrecruiters:{cid}",
                external_id=pid,
                url=f"https://jobs.smartrecruiters.com/{cid}/{pid}",
                title=p.get("name") or "",
                company=company or (p.get("company") or {}).get("name") or _title(cid),
                location=where or None,
                posted_at=parse_iso(p.get("releasedDate")),
                india_checked=india and country == "in",
                details=details_for(pid),
            )
        )
    return out


