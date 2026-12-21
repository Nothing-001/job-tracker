"""Oracle Recruiting Cloud careers sites (*.oraclecloud.com)."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from .base import DiscoveryError, RawPosting, SearchTerms, _join, _json, _text, _title
from .polite import _india_facets, _save_facet, _saved_facet, _send, client

# ------------------------------------------------------------------ Oracle Recruiting Cloud
# Texas Instruments, JPMorgan Chase, Oracle and many others run their careers sites on Oracle's "Candidate
# Experience". Its job list comes from the same public REST API that the careers page itself calls.
_ORACLE_HOST = re.compile(r"^[a-z0-9-]+\.fa(?:\.[a-z0-9-]+)?\.oraclecloud\.com$")
_ORACLE_SITE = re.compile(r"^[A-Za-z0-9_]{1,40}$")
# A few employers put their Oracle careers site on their own address. Only names listed here are accepted, so a
# pasted link can't point the app at an arbitrary host.
ORACLE_OWN_HOSTS = frozenset({"enterpriseplatform.dell.com"})


def is_oracle_host(host: str) -> bool:
    return bool(_ORACLE_HOST.match(host)) or host in ORACLE_OWN_HOSTS
ORACLE_PAGE = 25  # what the careers page itself asks for at a time


@dataclass(frozen=True)
class OracleSite:
    host: str  # e.g. edbz.fa.us2.oraclecloud.com
    site: str  # the site number, e.g. CX or CX_1001

    @property
    def key(self) -> str:
        return f"{self.host}/{self.site}"

    @property
    def api(self) -> str:
        return f"https://{self.host}/hcmRestApi/resources/latest"

    @property
    def careers_url(self) -> str:
        return f"https://{self.host}/hcmUI/CandidateExperience/en/sites/{self.site}/jobs"

    def job_url(self, job_id: str) -> str:
        return f"https://{self.host}/hcmUI/CandidateExperience/en/sites/{self.site}/job/{job_id}"


def oracle_site(key: str) -> OracleSite:
    """Accepts 'edbz.fa.us2.oraclecloud.com/CX' or a Candidate Experience link on an oraclecloud.com address (or on one
    of ORACLE_OWN_HOSTS)."""
    s = key.strip()
    if re.match(r"^https?://", s, re.I):
        parts = urlsplit(s)
        host = (parts.hostname or "").lower()
        m = re.search(r"/sites/([A-Za-z0-9_]+)", parts.path)
        site = m.group(1) if m else ""
    else:
        host, _, site = s.partition("/")
        host, site = host.lower(), site.strip("/")
    if not is_oracle_host(host) or not _ORACLE_SITE.match(site):
        raise ValueError(f"'{key}' isn't an Oracle careers site (like edbz.fa.us2.oraclecloud.com/CX).")
    return OracleSite(host, site)


def _oracle_date(value: str | None) -> datetime | None:
    try:
        return datetime.strptime((value or "")[:10], "%Y-%m-%d") if value else None
    except ValueError:
        return None


def fetch_oracle(key: str, company: str | None = None, terms: SearchTerms | None = None, max_jobs: int = 150) -> list[RawPosting]:
    site = oracle_site(key)
    name = company or _title(site.host.split(".")[0])
    what = f"{name} careers (Oracle)"
    india = terms.india if terms else True
    url = f"{site.api}/recruitingCEJobRequisitions"

    def block(c: httpx.Client, finder: str) -> dict:
        # The finder's ; , = separators go unencoded, exactly as the careers page sends them.
        q = f"onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={site.site}{finder}"
        items = _json(_send(c, "GET", f"{url}?{q}"), what).get("items") or []
        return items[0] if items else {}

    found: dict[str, dict] = {}

    def collect(c: httpx.Client, extra: str, limit: int) -> int:
        offset, total = 0, 0
        while offset < limit:
            b = block(c, f"{extra},limit={ORACLE_PAGE},offset={offset},sortBy=POSTING_DATES_DESC")
            batch = b.get("requisitionList") or []
            total = int(b.get("TotalJobsCount") or 0)
            for r in batch:
                if r.get("Id"):
                    found.setdefault(str(r["Id"]), r)
            offset += ORACLE_PAGE
            if not batch or offset >= total:
                break
        return total

    checked = False
    with client() as c:
        extra = ""
        saved = _saved_facet(f"oracle:{site.key}") if india else None
        if saved:
            extra, checked = saved, True
        elif india:
            facets = block(c, ",facetsList=LOCATIONS,limit=1").get("locationsFacet") or []
            country = next((f for f in facets if (f.get("Name") or "").strip().lower() == "india"), None)
            if country is None:
                return []  # nothing open in India on this site
            extra, checked = f",selectedLocationsFacet={country['Id']}", True
            _save_facet(f"oracle:{site.key}", extra)
        try:
            total = collect(c, extra, max_jobs)
        except DiscoveryError:
            _india_facets.pop(f"oracle:{site.key}", None)
            raise
        if saved and total == 0:
            _india_facets.pop(f"oracle:{site.key}", None)
        if total > max_jobs and terms:  # a big employer: search for your roles as well
            for q in terms.queries[:4]:
                kw = re.sub(r"[^A-Za-z0-9+#. -]", " ", q).strip().replace(" ", "%20")
                if kw:
                    collect(c, f"{extra},keyword=%22{kw}%22", ORACLE_PAGE * 2)

    def details_for(job_id: str) -> Callable[[], dict]:
        def run() -> dict:
            q = f"expand=all&onlyData=true&finder=ById;Id=%22{job_id}%22,siteNumber={site.site}"
            with client() as c:
                d = _json(_send(c, "GET", f"{site.api}/recruitingCEJobRequisitionDetails?{q}"), what)
            info = (d.get("items") or [{}])[0]
            parts = (info.get(k) for k in ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr"))
            desc = "\n\n".join(t for t in (_text(p) for p in parts) if t)
            locs = [info.get("PrimaryLocation"), *((x or {}).get("Name") for x in info.get("secondaryLocations") or [])]
            return {"description": desc, "location": _join(locs, "; ") or None}

        return run

    out = []
    for job_id, r in found.items():
        locs = [r.get("PrimaryLocation"), *((x or {}).get("Name") for x in r.get("secondaryLocations") or [])]
        out.append(
            RawPosting(
                source=f"oracle:{site.key}"[:60],
                external_id=job_id,
                url=site.job_url(job_id),
                title=r.get("Title") or "",
                company=name,
                location=_join(locs, "; ") or None,
                posted_at=_oracle_date(r.get("PostedDate")),
                india_checked=checked,
                details=details_for(job_id),
            )
        )
    return out


