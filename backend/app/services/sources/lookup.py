"""Is a stored job still up? Asked one job at a time, through the same public API or page the readers use.

The answer is True (the site still has it), False (the site says it isn't there) or None (unclear: an error, a
slow-down, robots.txt, a reply the app doesn't recognise). Only a plain "not found" counts as gone: a 404, an API's
empty answer, Himalayas sending a missing job's link to its search page, or, on a job page that carries schema.org
JobPosting data (the block Google for Jobs reads), an application deadline (validThrough) that has passed. So a
hiccup never says a job is gone; closing.py also wants the job missing from listings, or a second "not found" on a
later check, before it closes anything. The polite client keeps the pace and honours robots.txt, as it does for the
checks, and a job page you imported is fetched only if check_host allows its address.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlsplit

import httpx

from ...models import utcnow
from .base import DiscoveryError
from .eightfold import eightfold_host
from .oracle import oracle_site
from .polite import _send, check_host, client, resting
from .radancy import PAGE_HEADERS, job_posting_ld, ld_date, radancy_host
from .workday import workday_site

GONE = (404, 410)
_WORKDAY_HEADERS = {"Accept": "application/json", "Accept-Language": "en-US"}
_HIMALAYAS_JOB = re.compile(r"^/companies/[\w.-]+/jobs/[\w.-]+/?$")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _get(url: str, **kw) -> httpx.Response:
    with client() as c:
        return _send(c, "GET", url, **kw)


def _greenhouse(board: str, url: str, external_id: str | None) -> bool | None:
    jid = external_id if (external_id or "").isdigit() else None
    if not jid and (m := re.search(r"(?:/jobs/|[?&]gh_jid=)(\d+)", url)):
        jid = m.group(1)
    if not jid:
        return None
    r = _get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{jid}")
    if r.status_code in GONE:
        return False
    return True if r.status_code == 200 and (r.json() or {}).get("id") else None


def _lever_api(url: str) -> str:
    return "api.eu.lever.co" if (urlsplit(url).hostname or "").endswith(".eu.lever.co") else "api.lever.co"


def _lever(site: str, url: str, external_id: str | None) -> bool | None:
    pid = external_id if _UUID.fullmatch(external_id or "") else None
    if not pid and (m := _UUID.search(url)):
        pid = m.group(0)
    if not pid:
        return None
    r = _get(f"https://{_lever_api(url)}/v0/postings/{site}/{pid}")
    if r.status_code in GONE:
        return False
    return True if r.status_code == 200 and (r.json() or {}).get("id") else None


_CLOSED_WORDS = re.compile(
    r"no longer (?:accepting (?:any )?(?:applications|applicants|candidates|responses)|available|open|active|posted)"
    r"|(?:job|position|role|vacancy|posting|requisition|opportunity) (?:has been|was|is) (?:filled|closed|removed|taken down)"
    r"|(?:job|position|posting|requisition|listing) (?:has |is )?expired"
    r"|(?:job|position|role|page) (?:was |is )?not found|page (?:you(?:'re| are) looking for )?(?:can(?:'|’)?t|cannot|could not) be found"
    r"|applications? (?:for this (?:job|position|role) )?(?:are|is|have|has) (?:now )?closed",
    re.I)
_HEAD = re.compile(r"<(title|h1|h2)\b[^>]*>(.*?)</\1>", re.I | re.S)
_TAGS = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>|<[^>]+>", re.I | re.S)


def closed_by_text(html: str) -> bool:
    """A job page that says, in its title, headings or opening lines, that the job is closed: "This job is no longer
    accepting applications", "Position has been filled", "Page not found". Sites often keep such a page up with a 200
    answer. Only the top of the page counts, because a description further down may use the same words about
    something else."""
    top = " ".join(m.group(2) for m in _HEAD.finditer(html[:60000]))
    body = _TAGS.sub(" ", html[:60000])
    top += " " + " ".join(body.split())[:1200]
    return bool(_CLOSED_WORDS.search(re.sub(r"<[^>]+>", " ", top)))


def _from_page(r: httpx.Response) -> bool | None:
    """A job page's own answer: gone (404, a page that says it's closed, or a deadline that passed), open (its job
    data), else unclear."""
    if r.status_code in GONE:
        return False
    if r.status_code == 200 and closed_by_text(r.text):
        return False
    info = job_posting_ld(r.text) if r.status_code == 200 else None
    if not info:
        return None  # a page with no job data on it (a redirect, a page built by script) is unclear, not gone
    until = ld_date(info.get("validThrough"))
    return not (until and until < utcnow() - timedelta(days=1))


def _radancy(key: str, url: str, _external_id: str | None) -> bool | None:
    if urlsplit(url).hostname != radancy_host(key):
        return None
    return _from_page(_get(url, headers=PAGE_HEADERS))


def _himalayas(_key: str, url: str, _external_id: str | None) -> bool | None:
    parts = urlsplit(url)
    if parts.hostname != "himalayas.app" or not _HIMALAYAS_JOB.match(parts.path):
        return None
    r = _get(url, headers=PAGE_HEADERS)
    if r.is_redirect:  # a job Himalayas no longer has sends you to its search: /jobs?from=missing-job
        return False if "missing-job" in r.headers.get("location", "") else None
    return _from_page(r)


def _page(_key: str, url: str, _external_id: str | None) -> bool | None:
    """A job you imported from a site the app has no reader for: its own page, if it's a public address."""
    check_host(url)
    return _from_page(_get(url, headers=PAGE_HEADERS))


def _site_from[T](parse: Callable[[str], T], url: str, key: str) -> T:
    """The site a job's link is on. Stored source tokens stop at 60 characters, and a Workday site name can run
    longer (External-Rockwell-Automation-Early-Careers), so the link is the safer guide; the token is the fallback."""
    try:
        return parse(url)
    except ValueError:
        return parse(key)


def _workday(key: str, url: str, _external_id: str | None) -> bool | None:
    site, parts = _site_from(workday_site, url, key), urlsplit(url)
    path = re.sub(r"^/[a-z]{2}-[A-Z]{2}(?=/)", "", parts.path)  # a link copied from a browser may carry /en-US
    base = urlsplit(site.careers_url).path
    if parts.hostname != site.host or not path.startswith(base + "/job/"):
        return None
    r = _get(site.api + path[len(base):], headers=_WORKDAY_HEADERS)
    if r.status_code in GONE:
        return False
    return True if r.status_code == 200 and (r.json() or {}).get("jobPostingInfo") else None


def _oracle(key: str, url: str, _external_id: str | None) -> bool | None:
    m = re.search(r"/job/([\w-]{1,40})/?$", urlsplit(url).path)
    if not m:
        return None
    site = _site_from(oracle_site, url, key)
    r = _get(f"{site.api}/recruitingCEJobRequisitionDetails?onlyData=true"
             f"&finder=ById;Id=%22{m.group(1)}%22,siteNumber={site.site}")
    if r.status_code in GONE:
        return False
    if r.status_code != 200:
        return None
    items = (r.json() or {}).get("items")
    return None if items is None else bool(items)


def _eightfold(domain: str, url: str, _external_id: str | None) -> bool | None:
    """Eightfold sites answer on one of two APIs, so a job is gone only when neither has it."""
    m = re.search(r"/(\d{6,})/?$", urlsplit(url).path)
    if not m:
        return None
    pid, host = m.group(1), eightfold_host(domain)
    with client() as c:
        old = _send(c, "GET", f"https://{host}/api/pcsx/position_details",
                    params={"position_id": pid, "domain": domain, "hl": "en"})
        if old.status_code == 200 and (old.json() or {}).get("data"):
            return True
        new = _send(c, "GET", f"https://{host}/api/apply/v2/jobs/{pid}", params={"domain": domain})
    if new.status_code == 200:
        return True if new.json() else None
    return False if old.status_code in GONE and new.status_code in GONE else None


def _smartrecruiters(company: str, url: str, external_id: str | None) -> bool | None:
    pid = external_id or urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    if not re.fullmatch(r"[\w-]{1,60}", pid):
        return None
    r = _get(f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{pid}")
    if r.status_code in GONE:
        return False
    return True if r.status_code == 200 else None


def _url_host(_key: str, url: str) -> str | None:
    return urlsplit(url).hostname


@dataclass(frozen=True)
class Check:
    """How a platform's jobs are looked up: `ask` answers open / gone / unclear, and `host` says which site it asks
    (an API host, or the job's own page), so a lookup isn't spent on a site the app is leaving alone."""

    ask: Callable[[str, str, str | None], bool | None]  # (source key, job link, external id)
    host: Callable[[str, str], str | None]  # (source key, job link)


CHECKS: dict[str, Check] = {
    "greenhouse": Check(_greenhouse, lambda _k, _u: "boards-api.greenhouse.io"),
    "lever": Check(_lever, lambda _k, url: _lever_api(url)),
    "radancy": Check(_radancy, _url_host),
    "workday": Check(_workday, lambda key, url: urlsplit(_site_from(workday_site, url, key).api).hostname),
    "oracle": Check(_oracle, lambda key, url: urlsplit(_site_from(oracle_site, url, key).api).hostname),
    "eightfold": Check(_eightfold, lambda domain, _u: eightfold_host(domain)),
    "smartrecruiters": Check(_smartrecruiters, lambda _k, _u: "api.smartrecruiters.com"),
    "himalayas": Check(_himalayas, _url_host),
    "page": Check(_page, _url_host),
}
KEYLESS = ("himalayas", "page")  # sources whose token is just the kind
_UNCLEAR = (DiscoveryError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError)


def _check_for(source: str, url: str | None) -> tuple[Check, str] | None:
    kind, _, key = source.partition(":")
    check = CHECKS.get(kind)
    if check is None or not url or not (key or kind in KEYLESS):
        return None
    return check, key


def still_open(source: str, url: str | None, external_id: str | None = None) -> bool | None:
    """source: a source token, e.g. 'workday:adobe.wd5/external_experienced', or 'page' for a job page you
    imported; url: the job's link on that site."""
    found = _check_for(source, url)
    if found is None or url is None:
        return None
    check, key = found
    try:
        return check.ask(key, url, external_id)
    except _UNCLEAR:
        return None


def lookup_resting(source: str, url: str | None) -> bool:
    """Whether looking this job up now would be refused before a request is sent: the site it asks is in a bot-check
    wait or a cool-down (polite.resting)."""
    found = _check_for(source, url)
    if found is None or url is None:
        return False
    check, key = found
    try:
        host = check.host(key, url)
    except _UNCLEAR:
        return False
    return host is not None and resting(host)
