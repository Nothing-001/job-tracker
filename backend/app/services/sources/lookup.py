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

from ...clock import utcnow
from ...job_pages import says_closed
from ...textutil import parse_iso
from .base import BAD_DATA, PAGE_HEADERS, DiscoveryError
from .eightfold import eightfold_host
from .oracle import oracle_site
from .polite import check_host, client, resting
from .radancy import job_posting_ld
from .workday import HEADERS as WORKDAY_HEADERS
from .workday import WorkdaySite, workday_site

GONE = (404, 410)
_HIMALAYAS_JOB = re.compile(r"^/companies/[\w.-]+/jobs/[\w.-]+/?$")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _get(url: str, **kw) -> httpx.Response:
    with client() as c:
        return c.get(url, **kw)


def _has(r: httpx.Response, field: str) -> bool | None:
    """An API's answer about one job: gone, there (when the answer has this field), else unclear."""
    if r.status_code in GONE:
        return False
    return True if r.status_code == 200 and (r.json() or {}).get(field) else None


def _greenhouse(board: str, url: str, external_id: str | None) -> bool | None:
    jid = external_id if (external_id or "").isdigit() else None
    if not jid and (m := re.search(r"(?:/jobs/|[?&]gh_jid=|/embed/job_app\?(?:.*&)?token=)(\d+)", url)):
        jid = m.group(1)
    if not jid:
        return None
    return _has(_get(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{jid}"), "id")


def _lever_api(url: str) -> str:
    return "api.eu.lever.co" if (urlsplit(url).hostname or "").endswith(".eu.lever.co") else "api.lever.co"


def _lever(site: str, url: str, external_id: str | None) -> bool | None:
    pid = external_id if _UUID.fullmatch(external_id or "") else None
    if not pid and (m := _UUID.search(url)):
        pid = m.group(0)
    if not pid:
        return None
    return _has(_get(f"https://{_lever_api(url)}/v0/postings/{site}/{pid}"), "id")


_HEAD = re.compile(r"<(title|h1|h2)\b[^>]*>(.*?)</\1>", re.I | re.S)
_TAGS = re.compile(r"<(script|style|noscript|svg)\b.*?</\1>|<[^>]+>", re.I | re.S)


def closed_by_text(html: str) -> bool:
    """A job page, answered with a 200, that says at its top that the job is closed (job_pages.says_closed)."""
    headings = " ".join(m.group(2) for m in _HEAD.finditer(html[:60000]))
    return says_closed(_TAGS.sub(" ", headings), " ".join(_TAGS.sub(" ", html[:60000]).split()))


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
    until = parse_iso(info.get("validThrough"))
    return not (until and until < utcnow() - timedelta(days=1))


def _radancy(key: str, url: str, _external_id: str | None) -> bool | None:
    if urlsplit(url).hostname != key:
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


# Where some sites send you from a job they no longer have: /careers/errors/404.html (Bank of America), /careersUSI/Error (Deloitte).
# One that sends you to its job search says less: it may only want you to pick a country first.
_ERROR_PAGE = re.compile(r"/(?:errors?|404|(?:page|job)?[-_]?not[-_]?found|job[-_]?(?:closed|expired))(?:[/.]|$)", re.I)


def _page(_key: str, url: str, _external_id: str | None) -> bool | None:
    """A job on a site the app has no reader for (one you imported, or the company's own posting of a listed one): its page, if
    it's a public address."""
    check_host(url)
    r = _get(url, headers=PAGE_HEADERS)
    if r.is_redirect and _ERROR_PAGE.search(urlsplit(r.headers.get("location", "")).path):
        return False
    return _from_page(r)


def workday_path(site: WorkdaySite, url: str) -> str | None:
    """A job's path on its site, as the site's API takes it."""
    parts, base = urlsplit(url), urlsplit(site.careers_url).path
    path = re.sub(r"^/[a-z]{2}-[A-Z]{2}(?=/)", "", parts.path)  # a link copied from a browser may carry /en-US
    return path[len(base):].rstrip("/") if parts.hostname == site.host and path.startswith(base + "/job/") else None


def _workday(key: str, url: str, _external_id: str | None) -> bool | None:
    site = workday_site(key)
    path = workday_path(site, url)
    if path is None:
        return None
    r = _get(site.api + path, headers=WORKDAY_HEADERS)
    # A job that was taken down is "permission denied" here, not "not found" (ten companies, 23 Dec 2026).
    if r.status_code == 403 and (r.json() or {}).get("errorCode") == "S22":
        return False
    return _has(r, "jobPostingInfo")


def oracle_job(url: str) -> str | None:
    m = re.search(r"/job/([\w-]{1,40})/?$", urlsplit(url).path)
    return m.group(1) if m else None


def _oracle(key: str, url: str, _external_id: str | None) -> bool | None:
    job = oracle_job(url)
    if job is None:
        return None
    site = oracle_site(key)
    r = _get(f"{site.api}/recruitingCEJobRequisitionDetails?onlyData=true"
             f"&finder=ById;Id=%22{job}%22,siteNumber={site.site}")
    if r.status_code in GONE:
        return False
    if r.status_code != 200:
        return None
    items = (r.json() or {}).get("items")
    return None if items is None else bool(items)


_WORDS_AFTER = r"(?:-[^/]*)?"  # a link found elsewhere can go on behind the job's number: .../job/446706882405-2026-campus-hire


def eightfold_job(url: str) -> str | None:
    m = re.search(rf"/(\d{{6,}}){_WORDS_AFTER}/?$", urlsplit(url).path)
    return m.group(1) if m else None


def _eightfold(domain: str, url: str, _external_id: str | None) -> bool | None:
    """The newer of Eightfold's two APIs knows. The older one still has the record of a job that was taken down (Ericsson,
    23 Dec 2026), so it's only asked where the newer one isn't switched on, and only its "not found" says something."""
    pid, host = eightfold_job(url), eightfold_host(domain)
    if pid is None:
        return None
    with client() as c:
        newer = c.get(f"https://{host}/api/pcsx/position_details", params={"position_id": pid, "domain": domain, "hl": "en"})
        if newer.status_code == 404 and "position not found" in newer.text.lower():
            return False
        if newer.status_code == 200:
            return _has(newer, "data")
        older = c.get(f"https://{host}/api/apply/v2/jobs/{pid}", params={"domain": domain})
    return False if older.status_code in GONE else None


def smartrecruiters_posting(company: str, url: str, external_id: str | None) -> str | None:
    pid = external_id or urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    if (m := re.fullmatch(rf"(\d{{6,}}){_WORDS_AFTER}", pid)) and not _UUID.fullmatch(pid):
        pid = m.group(1)
    known = re.fullmatch(r"[\w-]{1,60}", pid)
    return f"https://api.smartrecruiters.com/v1/companies/{company}/postings/{pid}" if known else None


def _smartrecruiters(company: str, url: str, external_id: str | None) -> bool | None:
    posting = smartrecruiters_posting(company, url, external_id)
    if posting is None:
        return None
    r = _get(posting)
    return False if r.status_code == 200 and r.json().get("active") is False else _has(r, "active")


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
    "workday": Check(_workday, lambda key, _u: workday_site(key).host),
    "oracle": Check(_oracle, lambda key, _u: oracle_site(key).host),
    "eightfold": Check(_eightfold, lambda domain, _u: eightfold_host(domain)),
    "smartrecruiters": Check(_smartrecruiters, lambda _k, _u: "api.smartrecruiters.com"),
    "himalayas": Check(_himalayas, _url_host),
    "page": Check(_page, _url_host),
}
KEYLESS = ("himalayas", "page")  # sources whose token is just the kind
_UNCLEAR = (DiscoveryError, httpx.HTTPError, *BAD_DATA)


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
