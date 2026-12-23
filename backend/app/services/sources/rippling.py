"""Rippling job boards (ats.rippling.com/api/v2/board/<company>/jobs): paged, 100 openings a page."""

from .base import DiscoveryError, PartialResults, RawPosting, _join, _json, _title
from .polite import client

PAGE_SIZE = 100
MAX_PAGES = 20


def fetch_rippling(slug: str, company: str | None = None) -> list[RawPosting]:
    out: list[RawPosting] = []
    with client() as c:
        for page in range(MAX_PAGES):
            try:
                data = _json(c.get(f"https://ats.rippling.com/api/v2/board/{slug}/jobs", params={"page": page, "pageSize": PAGE_SIZE}),
                             f"Rippling board '{slug}'")
            except DiscoveryError as e:
                if out:  # a later page failed: keep what the earlier pages listed
                    raise PartialResults(str(e), out) from None
                raise
            for j in data.get("items") or []:
                locs = j.get("locations") or []
                places = [_join([x.get("city") or x.get("name"), x.get("country")]) for x in locs]
                if any(x.get("workplaceType") == "REMOTE" for x in locs):
                    places.append("Remote")
                out.append(
                    RawPosting(
                        source=f"rippling:{slug}",
                        external_id=str(j.get("id") or ""),
                        url=j.get("url"),
                        title=j.get("name") or "",
                        company=company or _title(slug),
                        location=_join(places, "; ") or None,
                    )
                )
            if page + 1 >= int(data.get("totalPages") or 0):
                break
    return out
