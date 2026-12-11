"""Workable careers pages (apply.workable.com)."""



from ...textutil import parse_iso
from .base import RawPosting, _join, _json, _text, _title
from .polite import client


# ------------------------------------------------------------------ Workable
def fetch_workable(slug: str, company: str | None = None) -> list[RawPosting]:
    with client() as c:
        data = _json(
            c.get(f"https://apply.workable.com/api/v1/widget/accounts/{slug}", params={"details": "true"}),
            f"Workable account '{slug}'",
        )
    name = company or data.get("name") or _title(slug)
    out = []
    for j in data.get("jobs", []):
        places = [
            _join([loc.get("city"), loc.get("region"), loc.get("country")])
            for loc in j.get("locations") or []
            if isinstance(loc, dict) and not loc.get("hidden")
        ] or [_join([j.get("city"), j.get("state"), j.get("country")])]
        loc = _join(places, "; ")
        if j.get("telecommuting") and "remote" not in loc.lower():
            loc = _join([loc, "Remote"])
        out.append(
            RawPosting(
                source=f"workable:{slug}",
                external_id=j.get("shortcode") or j.get("code"),
                url=j.get("shortlink") or j.get("url") or j.get("application_url"),
                title=j.get("title") or "",
                company=name,
                location=loc or None,
                description=_text(j.get("description")),
                posted_at=parse_iso(j.get("published_on") or j.get("created_at")),
            )
        )
    return out


