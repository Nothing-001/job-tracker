"""Oracle Recruiting Cloud careers sites (*.oraclecloud.com)."""

import re
from dataclasses import dataclass
from functools import partial
from urllib.parse import urlsplit

import httpx

from .base import RawPosting, SearchTerms, _dated, _join, _json, _texts, _title
from .polite import _save_facet, _saved_facet, _with_facet, client, get_json

# Texas Instruments, JPMorgan Chase, Oracle and many others run their careers sites on Oracle's "Candidate
# Experience". Its job list comes from the same public REST API that the careers page itself calls.
_ORACLE_HOST = re.compile(r"^[a-z0-9-]+\.fa(?:\.[a-z0-9-]+)?\.oraclecloud\.com$")
_ORACLE_SITE = re.compile(r"^[A-Za-z0-9_]{1,40}$")
# A few employers put their Oracle careers site on their own address. Only names listed here are accepted, so a
# pasted link can't point the app at an arbitrary host.
ORACLE_OWN_HOSTS = frozenset({"enterpriseplatform.dell.com"})
PAGE = 25  # what the careers page itself asks for at a time


def is_oracle_host(host: str) -> bool:
    return bool(_ORACLE_HOST.match(host)) or host in ORACLE_OWN_HOSTS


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


def _keyword(text: str) -> str:
    """A search for these words, as part of a finder ('' when nothing searchable is left of them)."""
    words = " ".join(re.sub(r"[^A-Za-z0-9+#. -]", " ", text).split())
    return f",keyword=%22{words.replace(' ', '%20')}%22" if words else ""


class _Search:
    """One pass over a careers site: what its searches list, by job id."""

    def __init__(self, c: httpx.Client, site: OracleSite, what: str):
        self.c, self.site, self.what = c, site, what
        self.found: dict[str, dict] = {}

    def page(self, finder: str) -> dict:
        # The finder's ; , = separators go unencoded, exactly as the careers page sends them.
        q = f"onlyData=true&expand=requisitionList.secondaryLocations&finder=findReqs;siteNumber={self.site.site}{finder}"
        items = _json(self.c.get(f"{self.site.api}/recruitingCEJobRequisitions?{q}"), self.what).get("items") or []
        return items[0] if items else {}

    def collect(self, finder: str, limit: int) -> int:
        """Read up to `limit` jobs; returns how many the search has in all."""
        offset, total = 0, 0
        while offset < limit:
            page = self.page(f"{finder},limit={PAGE},offset={offset},sortBy=POSTING_DATES_DESC")
            batch = page.get("requisitionList") or []
            total = int(page.get("TotalJobsCount") or 0)
            for r in batch:
                if r.get("Id"):
                    self.found.setdefault(str(r["Id"]), r)
            offset += PAGE
            if not batch or offset >= total:
                break
        return total

    def india(self) -> tuple[str | None, bool]:
        """The filter that limits this site to India (None when nothing is open there), and whether it was saved."""
        key = f"oracle:{self.site.key}"
        if saved := _saved_facet(key):
            return saved, True
        countries = self.page(",facetsList=LOCATIONS,limit=1").get("locationsFacet") or []
        country = next((f for f in countries if (f.get("Name") or "").strip().lower() == "india"), None)
        if country is None:
            return None, False
        finder = f",selectedLocationsFacet={country['Id']}"
        _save_facet(key, finder)
        return finder, False


def fetch_oracle(key: str, company: str | None = None, terms: SearchTerms | None = None, max_jobs: int = 150) -> list[RawPosting]:
    site = oracle_site(key)
    name = company or _title(site.host.split(".")[0])
    what = f"{name} careers (Oracle)"
    india = terms.india if terms else True
    with client() as c:
        search = _Search(c, site, what)
        finder, was_saved = search.india() if india else ("", False)
        if finder is None:
            return []
        total = _with_facet(f"oracle:{site.key}", was_saved, lambda: search.collect(finder, max_jobs))
        if total > max_jobs and terms:  # a big employer: search for your roles as well
            for q in terms.queries[:4]:
                if words := _keyword(q):
                    search.collect(finder + words, PAGE * 2)
    return [_posting(site, name, what, job_id, r, india) for job_id, r in search.found.items()]


def _posting(site: OracleSite, name: str, what: str, job_id: str, r: dict, india_checked: bool) -> RawPosting:
    return RawPosting(
        source=f"oracle:{site.key}",
        external_id=job_id,
        url=site.job_url(job_id),
        title=r.get("Title") or "",
        company=name,
        location=_places(r),
        posted_at=_dated((r.get("PostedDate") or "")[:10], "%Y-%m-%d"),
        india_checked=india_checked,
        details=partial(oracle_details, site, what, job_id),
    )


def _places(job: dict) -> str | None:
    return _join([job.get("PrimaryLocation"), *((x or {}).get("Name") for x in job.get("secondaryLocations") or [])], "; ") or None


def oracle_details(site: OracleSite, what: str, job_id: str) -> dict:
    q = f"expand=all&onlyData=true&finder=ById;Id=%22{job_id}%22,siteNumber={site.site}"
    info = (get_json(f"{site.api}/recruitingCEJobRequisitionDetails?{q}", what).get("items") or [{}])[0]
    parts = ("ExternalDescriptionStr", "ExternalResponsibilitiesStr", "ExternalQualificationsStr")
    text = _texts(info.get(k) for k in parts) or _texts([info.get("ShortDescriptionStr")])  # all that Honeywell says of some jobs
    return {"description": text, "location": _places(info)}


def find_oracle(key: str, company: str, title: str) -> list[RawPosting]:
    """What the site's own search returns for a job's title, with the India filter the last check found, if any."""
    site, what, words = oracle_site(key), f"{company} careers (Oracle)", _keyword(title)
    if not words:
        return []
    with client() as c:
        page = _Search(c, site, what).page(f"{_saved_facet(f'oracle:{site.key}') or ''}{words},limit={PAGE},offset=0")
    return [_posting(site, company, what, str(r["Id"]), r, False) for r in page.get("requisitionList") or [] if r.get("Id")]
