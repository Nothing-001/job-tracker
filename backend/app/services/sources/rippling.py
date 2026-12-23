"""Rippling job boards (ats.rippling.com/api/v2/board/<company>/jobs): paged, 100 openings a page, without descriptions.
Each job's own is in Rippling's documented public API, at another address."""

import re
from functools import partial

from .base import DiscoveryError, PartialResults, RawPosting, _join, _json, _texts, _title
from .polite import client, get_json

PAGE_SIZE = 100
MAX_PAGES = 20


def fetch_rippling(slug: str, company: str | None = None) -> list[RawPosting]:
    out: list[RawPosting] = []
    what = f"Rippling board '{slug}'"
    with client() as c:
        for page in range(MAX_PAGES):
            try:
                data = _json(c.get(f"https://ats.rippling.com/api/v2/board/{slug}/jobs", params={"page": page, "pageSize": PAGE_SIZE}), what)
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
                        details=partial(rippling_details, slug, j.get("url") or "", what),
                    )
                )
            if page + 1 >= int(data.get("totalPages") or 0):
                break
    return out


def rippling_details(slug: str, url: str, what: str) -> dict:
    """What one job says: the role's text, then the company's, because what a job asks for shouldn't come last. Its
    `createdOn` isn't taken for the day it was posted: a job can be drafted long before."""
    job = re.search(r"/jobs/([\w-]{8,60})(?:[/?#]|$)", url)
    if not job:
        return {}
    said = get_json(f"https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs/{job[1]}", what).get("description") or {}
    return {"description": _texts([said.get("role"), said.get("company")])}
