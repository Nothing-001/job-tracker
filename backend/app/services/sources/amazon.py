"""Amazon's own careers site (amazon.jobs)."""

from datetime import datetime
from typing import Any

from .base import RawPosting, SearchTerms, _json, _text
from .polite import client


# ------------------------------------------------------------------ Amazon
def fetch_amazon(terms: SearchTerms) -> list[RawPosting]:
    found: dict[str, dict] = {}
    with client() as c:
        for q in terms.queries[:4] or ["software"]:
            params: dict[str, Any] = {"base_query": q, "result_limit": 100, "offset": 0, "sort": "recent"}
            if terms.india:
                params["normalized_country_code[]"] = "IND"
            data = _json(c.get("https://www.amazon.jobs/en/search.json", params=params), "Amazon jobs")
            for j in data.get("jobs") or []:
                found.setdefault(str(j.get("id_icims") or j.get("id")), j)
    out = []
    for jid, j in found.items():
        posted = None
        try:
            posted = datetime.strptime(j.get("posted_date") or "", "%B %d, %Y")
        except ValueError:
            pass
        desc = "\n\n".join(
            _text(j.get(k)) for k in ("description", "basic_qualifications", "preferred_qualifications") if j.get(k)
        )
        out.append(
            RawPosting(
                source="amazon",
                external_id=jid,
                url="https://www.amazon.jobs" + (j.get("job_path") or f"/en/jobs/{jid}"),
                title=j.get("title") or "",
                company="Amazon Web Services (AWS)" if j.get("business_category") == "aws" else "Amazon",
                location=j.get("normalized_location") or j.get("location"),
                description=desc,
                posted_at=posted,
                india_checked=terms.india and j.get("country_code") == "IND",
            )
        )
    return out


