"""Ashby job boards (api.ashbyhq.com)."""

from functools import partial

from ...textutil import parse_iso
from ..pay import Pay, make_pay, parse_pay, period_from
from .base import RawPosting, _join, _text, _title, _with
from .polite import get_json


def fetch_ashby(slug: str, company: str | None = None) -> list[RawPosting]:
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}", f"Ashby board '{slug}'",
                    params={"includeCompensation": "true"})
    out = []
    for j in data.get("jobs", []):
        if j.get("isListed") is False:
            continue
        address = (j.get("address") or {}).get("postalAddress") or {}
        loc = _join([j.get("location"), *((s or {}).get("location") for s in j.get("secondaryLocations") or [])], "; ")
        remote = j.get("isRemote") or j.get("workplaceType") == "Remote"
        out.append(
            RawPosting(
                source=f"ashby:{slug}",
                external_id=j.get("id"),
                url=j.get("jobUrl") or j.get("applyUrl"),
                title=j.get("title") or "",
                company=company or _title(slug),
                location=_with(_with(loc, address.get("addressCountry")), "Remote" if remote else None) or None,
                description=j.get("descriptionPlain") or partial(_text, j.get("descriptionHtml")),
                posted_at=parse_iso(j.get("publishedAt")),
                pay=_pay(j.get("compensation") or {}),
            )
        )
    return out


def _pay(comp: dict) -> Pay | None:
    """Ashby's compensation summary: the salary component, else its one-line summary text."""
    for part in comp.get("summaryComponents") or []:
        if "salary" in (part.get("compensationType") or "").lower():
            pay = make_pay(part.get("minValue"), part.get("maxValue"), part.get("currencyCode"),
                           period_from(part.get("interval")) or "year", note="Stated in the posting (compensation)")
            if pay:
                return pay
    return parse_pay(comp.get("scrapeableCompensationSalarySummary") or comp.get("compensationTierSummary"), assume_pay=True)
