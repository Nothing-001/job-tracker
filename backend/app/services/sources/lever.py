"""Lever job sites (api.lever.co)."""



from ...textutil import html_to_text, parse_iso
from ..pay import make_pay, parse_pay, period_from
from .base import BoardNotFound, DiscoveryError, RawPosting, _join, _title, is_indian
from .polite import client


# ------------------------------------------------------------------ Lever
def fetch_lever(slug: str, company: str | None = None) -> list[RawPosting]:
    data = None
    with client() as c:
        for host in ("https://api.lever.co", "https://api.eu.lever.co"):
            r = c.get(f"{host}/v0/postings/{slug}", params={"mode": "json"})
            if r.status_code == 200:
                data = r.json()
                break
            if r.status_code != 404:
                raise DiscoveryError(f"Lever site '{slug}' returned {r.status_code}.")
    if data is None:
        raise BoardNotFound(f"Lever site '{slug}' not found (the company may have moved to another careers site).")
    out = []
    for j in data:
        parts = [j.get("descriptionPlain") or ""]
        for lst in j.get("lists") or []:
            items, _ = html_to_text(lst.get("content") or "")
            parts.append(f"{lst.get('text', '')}\n{items}")
        parts.append(j.get("additionalPlain") or "")
        cats = j.get("categories") or {}
        loc = _join([cats.get("location"), *(cats.get("allLocations") or [])], "; ")
        if j.get("country") == "IN" and not is_indian(loc):
            loc = _join([loc, "India"])
        if j.get("workplaceType") == "remote" and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        sr = j.get("salaryRange") if isinstance(j.get("salaryRange"), dict) else {}
        pay = make_pay(sr.get("min"), sr.get("max"), sr.get("currency"), period_from(sr.get("interval")) or "year",
                       note="Stated in the posting (salary range)") if sr else None
        out.append(
            RawPosting(
                source=f"lever:{slug}",
                external_id=j.get("id"),
                url=j.get("hostedUrl"),
                title=j.get("text") or "",
                company=company or _title(slug),
                location=loc or None,
                description="\n\n".join(p for p in parts if p.strip()),
                posted_at=parse_iso(j.get("createdAt")),
                pay=pay or parse_pay(j.get("salaryDescriptionPlain"), assume_pay=True),
            )
        )
    return out


