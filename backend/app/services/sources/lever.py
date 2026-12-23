"""Lever job sites (api.lever.co)."""

from functools import partial

from ...textutil import html_to_text, parse_iso
from ..pay import make_pay, parse_pay, period_from
from .base import RawPosting, _join, _json, _title, _with, is_indian
from .polite import client


def fetch_lever(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        for host in ("api.lever.co", "api.eu.lever.co"):
            r = c.get(f"https://{host}/v0/postings/{slug}", params={"mode": "json"})
            if r.status_code != 404:
                break
    out = []
    for j in _json(r, f"Lever site '{slug}'"):
        cats, salary = j.get("categories") or {}, j.get("salaryRange") or {}
        loc = _join([cats.get("location"), *(cats.get("allLocations") or [])], "; ")
        if j.get("country") == "IN" and not is_indian(loc):
            loc = _join([loc, "India"])
        out.append(
            RawPosting(
                source=f"lever:{slug}",
                external_id=j.get("id"),
                url=j.get("hostedUrl"),
                title=j.get("text") or "",
                company=company or _title(slug),
                location=_with(loc, "Remote" if j.get("workplaceType") == "remote" else None) or None,
                description=partial(_about, j),
                posted_at=parse_iso(j.get("createdAt")),
                pay=make_pay(salary.get("min"), salary.get("max"), salary.get("currency"),
                             period_from(salary.get("interval")) or "year", note="Stated in the posting (salary range)")
                or parse_pay(j.get("salaryDescriptionPlain"), assume_pay=True),
            )
        )
    return out


def _about(j: dict) -> str:
    lists = [f"{x.get('text', '')}\n{html_to_text(x.get('content'))}" for x in j.get("lists") or []]
    parts = [j.get("descriptionPlain") or "", *lists, j.get("additionalPlain") or ""]
    return "\n\n".join(p for p in parts if p.strip())
