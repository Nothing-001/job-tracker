"""Find a job on a company's own careers site by its title, with one search request.

A job from an alert email (LinkedIn and the like) can't be checked where it came from, so closing.py follows the same
job on the company's own site. A check's usual listing of a big site is a capped search for your roles and can leave
that job out; this asks the site's own search for the title, the way its careers page does when you type it in.
Workday, Eightfold and Oracle sites can be searched; full boards (Greenhouse, Lever...) list every job anyway.
"""

import re

from .base import DiscoveryError, RawPosting, _join, _json
from .eightfold import eightfold_host
from .oracle import oracle_site
from .polite import _saved_facet, _send, client
from .workday import workday_site

SEARCHABLE = ("workday", "eightfold", "oracle")
_HEADERS = {"Content-Type": "application/json", "Accept": "application/json", "Accept-Language": "en-US"}


def _workday(key: str, company: str, title: str) -> list[RawPosting]:
    site = workday_site(key)
    facets = _saved_facet(f"workday:{site.key}") or {}  # the India filter the last check found, if any
    with client() as c:
        r = _send(c, "POST", f"{site.api}/jobs", headers=_HEADERS,
                  json={"appliedFacets": facets, "limit": 20, "offset": 0, "searchText": title})
    data = _json(r, f"{company} careers (Workday)")
    return [
        RawPosting(source=f"workday:{site.key}"[:60], title=p.get("title") or "", company=company,
                   location=p.get("locationsText") or None, url=site.job_url(p["externalPath"]))
        for p in data.get("jobPostings") or [] if p.get("externalPath")
    ]


def _eightfold(domain: str, company: str, title: str) -> list[RawPosting]:
    host = eightfold_host(domain)
    with client() as c:
        r = _send(c, "GET", f"https://{host}/api/pcsx/search", params={"domain": domain, "query": title, "start": 0})
    if r.status_code == 403 and "not enabled" in r.text.lower():
        raise DiscoveryError(f"{company}'s careers site has no title search the app can use")
    out = []
    for p in ((_json(r, f"{company} careers").get("data") or {}).get("positions") or []):
        if not p.get("id"):
            continue
        locs = p.get("locations") or p.get("standardizedLocations") or []
        path = p.get("positionUrl") or f"/careers/job/{p['id']}"
        out.append(RawPosting(source=f"eightfold:{domain}", title=p.get("name") or "", company=company,
                              location=_join(locs if isinstance(locs, list) else [str(locs)], "; ") or None,
                              url=f"https://{host}{path}" if path.startswith("/") else path))
    return out


def _oracle(key: str, company: str, title: str) -> list[RawPosting]:
    site = oracle_site(key)
    kw = re.sub(r"[^A-Za-z0-9+#. -]", " ", title)
    kw = re.sub(r"\s+", " ", kw).strip().replace(" ", "%20")
    if not kw:
        return []
    extra = _saved_facet(f"oracle:{site.key}") or ""
    q = (f"onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site.site}{extra},"
         f"keyword=%22{kw}%22,limit=25,offset=0")
    with client() as c:
        r = _send(c, "GET", f"{site.api}/recruitingCEJobRequisitions?{q}")
    items = _json(r, f"{company} careers (Oracle)").get("items") or []
    reqs = (items[0] if items else {}).get("requisitionList") or []
    return [
        RawPosting(source=f"oracle:{site.key}"[:60], title=x.get("Title") or "", company=company,
                   location=_join([x.get("PrimaryLocation"),
                                   *((s or {}).get("Name") for s in x.get("secondaryLocations") or [])], "; ") or None,
                   url=site.job_url(str(x["Id"])))
        for x in reqs if x.get("Id")
    ]


_FINDERS = {"workday": _workday, "eightfold": _eightfold, "oracle": _oracle}


def find_by_title(source: str, company: str, title: str) -> list[RawPosting]:
    """Jobs the site's own search returns for this title. Raises DiscoveryError (or an httpx error) when it fails."""
    kind, _, key = source.partition(":")
    finder = _FINDERS.get(kind)
    if finder is None or not key or not title.strip():
        return []
    return finder(key, company, title.strip()[:200])
