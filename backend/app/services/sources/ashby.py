"""Ashby job boards (api.ashbyhq.com)."""

from typing import Any

from ...textutil import parse_iso
from ..pay import Pay, make_pay, parse_pay, period_from
from .base import RawPosting, _join, _json, _text, _title
from .polite import client


# ------------------------------------------------------------------ Ashby
def fetch_ashby(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        data = _json(
            c.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", params={"includeCompensation": "true"}),
            f"Ashby board '{slug}'",
        )
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        addr = (j.get("address") or {}).get("postalAddress") or {}
        loc = _join([j.get("location"), *((s or {}).get("location") for s in j.get("secondaryLocations") or [])], "; ")
        country = addr.get("addressCountry")
        if country and country.lower() not in loc.lower():
            loc = _join([loc, country])
        if (j.get("isRemote") or j.get("workplaceType") == "Remote") and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        out.append(
            RawPosting(
                source=f"ashby:{slug}",
                external_id=j.get("id"),
                url=j.get("jobUrl") or j.get("applyUrl"),
                title=j.get("title") or "",
                company=company or _title(slug),
                location=loc or None,
                description=j.get("descriptionPlain") or _text(j.get("descriptionHtml")),
                posted_at=parse_iso(j.get("publishedAt")),
                pay=_ashby_pay(j.get("compensation")),
            )
        )
    return out


def _ashby_pay(comp: Any) -> Pay | None:
    """Ashby's compensation summary: the salary component, else its one-line summary text."""
    if not isinstance(comp, dict):
        return None
    for part in comp.get("summaryComponents") or []:
        if isinstance(part, dict) and "salary" in (part.get("compensationType") or "").lower():
            pay = make_pay(part.get("minValue"), part.get("maxValue"), part.get("currencyCode"),
                           period_from(part.get("interval")) or "year", note="Stated in the posting (compensation)")
            if pay:
                return pay
    return parse_pay(comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary"),
                     assume_pay=True)


