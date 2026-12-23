"""Amazon's own careers site (amazon.jobs)."""

from functools import partial
from typing import Any

from .base import RawPosting, SearchTerms, _dated, _json, _texts
from .polite import client


def fetch_amazon(terms: SearchTerms) -> list[RawPosting]:
    found: dict[str, dict] = {}
    with client() as c:
        for q in terms.queries[:4]:
            params: dict[str, Any] = {"base_query": q, "result_limit": 100, "offset": 0, "sort": "recent"}
            if terms.india:
                params["normalized_country_code[]"] = "IND"
            for j in _json(c.get("https://www.amazon.jobs/en/search.json", params=params), "Amazon jobs").get("jobs") or []:
                found.setdefault(str(j.get("id_icims") or j.get("id")), j)
    return [
        RawPosting(
            source="amazon",
            external_id=jid,
            url="https://www.amazon.jobs" + (j.get("job_path") or f"/en/jobs/{jid}"),
            title=j.get("title") or "",
            company="Amazon Web Services (AWS)" if j.get("business_category") == "aws" else "Amazon",
            location=j.get("normalized_location") or j.get("location"),
            description=partial(_texts, [j.get(k) for k in ("description", "basic_qualifications", "preferred_qualifications")]),
            posted_at=_dated(j.get("posted_date"), "%B %d, %Y"),
            india_checked=terms.india and j.get("country_code") == "IND",
        )
        for jid, j in found.items()
    ]
