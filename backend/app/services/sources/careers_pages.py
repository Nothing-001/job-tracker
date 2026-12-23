"""Companies' own careers pages, read one by one ("site:<name>").

Their hiring system has no shared public feed, so each has a small reader of its own: it reads only what the
page itself shows or loads for a visitor, through the same polite client as every other source (robots.txt, pacing,
retry on 429, stop on a bot check). A company is added here only after its robots.txt and terms were read and
allow it. A reader lists the whole board or India's part of it, which also tells the closing rules what a job
missing from a check means.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from urllib.parse import quote, quote_plus

from ...textutil import parse_iso
from .base import (
    PAGE_HEADERS,
    DiscoveryError,
    RawPosting,
    SearchTerms,
    _dated,
    _epoch,
    _escaped,
    _join,
    _json,
    _ok,
    _texts,
    is_indian,
)
from .polite import client, get_json


@dataclass(frozen=True)
class CareersPage:
    name: str
    careers: str  # the page a person opens
    fetch: Callable[[], list[RawPosting]]


def _page(url: str, what: str) -> str:
    with client() as c:
        return _ok(c.get(url, headers=PAGE_HEADERS), what).content.decode("utf-8", errors="replace")


def _found(pattern: str, page: str) -> str:
    """The text of the first match's group, or ''."""
    m = re.search(pattern, page, re.S)
    return _escaped(m.group(1)).strip() if m else ""


# ------------------------------------------------------------------ D. E. Shaw India
# Every opening is on the careers page itself, tagged with the office codes of the India offices.
_DESHAW = "https://www.deshawindia.com"
_DESHAW_OFFICES = {"HYD": "Hyderabad", "BLR": "Bengaluru", "GGM": "Gurugram"}
_DESHAW_JOB = re.compile(r'<div class="job" data-job-id="(\d+)">(.*?)(?=<div class="job" data-job-id="|$)', re.S)


def fetch_deshaw() -> list[RawPosting]:
    what = "D. E. Shaw India careers"
    out = []
    for job_id, block in _DESHAW_JOB.findall(_page(f"{_DESHAW}/careers", what)):
        link, title = _found(r'<a [^>]*href="(/careers/[^"#?]+)"', block), _found(r'class="job-display-name">(.*?)</span>', block)
        if not link or not title or "/all-positions-in-" in link:  # those are category pages, not openings
            continue
        offices = [code.strip() for code in _found(r'class="location">(.*?)</span>', block).split("/")]
        out.append(RawPosting(
            source="site:deshaw", external_id=job_id, url=_DESHAW + link, title=title, company="D. E. Shaw India",
            location=_join([_DESHAW_OFFICES.get(code, code) for code in offices], "; ") or None,
            description=_join([_found(r'class="category">(.*?)</p>', block),
                               _found(r'class="job-display-name">.*?</span><span>(.*?)</span>', block)], "\n\n") or None,
            india_checked=True,  # these offices are all in India
        ))
    if not out:
        raise DiscoveryError(f"{what}: no openings were found on the page (it may have changed).")
    return out


# ------------------------------------------------------------------ Google Careers
# The results page carries its first 20 jobs as data in the page itself. Its robots.txt keeps automated tools off
# the page=N links, so a check reads page one of one search per role you look for (and one with no role), never more:
# a listing of what those searches found, not of everything Google has open.
_GOOGLE = "https://www.google.com/about/careers/applications/jobs/results"
_GOOGLE_DATA = re.compile(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel", re.S)
_GOOGLE_SLUG = re.compile(r"jobs/results/(\d+)-([a-z0-9-]+)")


def fetch_google_careers(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "Google careers"
    queries = ["", *[q for q in (terms.queries[:3] if terms else []) if q]]
    found: dict[str, RawPosting] = {}
    for q in queries:
        page = _page(f"{_GOOGLE}/?location=India" + (f"&q={quote_plus(q)}" if q else ""), what)
        slugs = dict(_GOOGLE_SLUG.findall(page))
        m = _GOOGLE_DATA.search(page)
        if not m:
            raise DiscoveryError(f"{what}: the page didn't carry its job data (it may have changed).")
        for j in json.loads(m.group(1))[0] or []:
            jid, title = str(j[0]), str(j[1])
            location = _join([loc[0] for loc in j[9] or []], "; ")
            if jid in found or not title or not is_indian(location):
                continue
            slug = slugs.get(jid)
            found[jid] = RawPosting(
                source="googlecareers:india", external_id=jid, title=title, company="Google", location=location or None,
                url=f"{_GOOGLE}/{jid}" + (f"-{slug}" if slug else ""),
                description=partial(_texts, [x[1] for x in (j[3], j[4]) if x]),
                posted_at=_epoch((j[12] or [None])[0]),
                india_checked=True,
            )
    return list(found.values())


# ------------------------------------------------------------------ MakeMyTrip
# Its careers page loads every opening from its own JSON API (/api/jobs), and one job's text from /api/jobDetails.
_MMT = "https://careers.makemytrip.com"


def fetch_makemytrip() -> list[RawPosting]:
    what = "MakeMyTrip careers"
    jobs = get_json(f"{_MMT}/api/jobs", what).get("allJobs")
    if jobs is None:
        raise DiscoveryError(f"{what}: its job list wasn't in the expected form (the page may have changed).")
    out = []
    for j in jobs:
        if not j.get("post_on_careers_page") or not j.get("job_id") or not j.get("job_title"):
            continue
        jid, title = str(j["job_id"]), str(j["job_title"]).strip()
        location = _join([re.sub(r"\s*\(.*?\)\s*$", "", x) for x in j.get("location") or []], "; ")
        if (j.get("location_country") or "").strip().lower() != "india" and not is_indian(location):
            continue
        slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-") or "job"
        years = f"{j['experience_from']}-{j['experience_to']} years" if j.get("experience_to") not in (None, "") else None
        facts = _join([j.get("department"), years], "\n")
        out.append(RawPosting(
            source="site:makemytrip", external_id=jid, url=f"{_MMT}/opportunity/{jid}/{slug}", title=title,
            company="MakeMyTrip", location=location or None, india_checked=True,
            description=facts or None,
            posted_at=_dated(j.get("job_created_timestamp"), "%d-%m-%Y %H:%M:%S"), details=partial(_mmt_details, jid, facts),
        ))
    return out


def _mmt_details(job_id: str, facts: str) -> dict:
    data = get_json(f"{_MMT}/api/jobDetails?jobId={quote_plus(job_id)}", "MakeMyTrip careers").get("data") or {}
    return {"description": _join([facts, _escaped(data.get("job_decription"))], "\n\n")}


# ------------------------------------------------------------------ MediaTek
# Its careers page asks its own tRPC endpoint (job.getJobs) for 100 jobs a page; robots.txt only keeps tools off /strapi/.
_MTK = "https://careers.mediatek.com"
_MTK_PAGE = 100
_MTK_MAX_PAGES = 12


def fetch_mediatek() -> list[RawPosting]:
    out: list[RawPosting] = []
    with client() as c:
        page, pages = 1, 1
        while page <= min(pages, _MTK_MAX_PAGES):
            query = {"0": {"json": {"locales": "en_US", "page": page, "jobQueryInfo": {}, "sortBy": "publishedDate",
                                    "order": "DESC", "limit": _MTK_PAGE,
                                    "filters": {"categorys": [], "workExperiences": [], "locations": [], "programs": []}}}}
            asked = quote(json.dumps(query, separators=(",", ":")))
            answer = _json(c.get(f"{_MTK}/api/trpc/job.getJobs?batch=1&input={asked}"), "MediaTek careers")
            result = answer[0]["result"]["data"]["json"]
            pages = int(result["pagination"]["total_pages"])
            for j in result["jobs"]:
                props = j.get("properties") or {}
                place = ((props.get("location") or {}).get("code") or "").strip()
                if not j.get("id") or not j.get("title") or not is_indian(place):
                    continue
                out.append(RawPosting(
                    source="site:mediatek", external_id=str(j["id"]), url=f"{_MTK}/en/jobs/{j['id']}", title=str(j["title"]).strip(),
                    company="MediaTek", location=place, india_checked=True, posted_at=parse_iso(j.get("publishedDate")),
                    description=_join([(props.get("category") or {}).get("label"), j.get("description")], "\n\n") or None,
                ))
            page += 1
    return out


# ------------------------------------------------------------------ Tata Elxsi
# The openings are on the careers page itself, eight to a page (?page=N), with the offices, years and degrees.
_TEL = "https://www.tataelxsi.com"
_TEL_JOB = re.compile(r'<div class="jjbcdeo1 [^"]*">(.*?)(?=<div class="jjbcdeo1 |</div>\s*</div>\s*<(?:div|/div|script)|$)', re.S)
_TEL_MAX_PAGES = 40


def fetch_tataelxsi() -> list[RawPosting]:
    what = "Tata Elxsi careers"
    out: dict[str, RawPosting] = {}
    page = last = 1
    while page <= min(last, _TEL_MAX_PAGES):
        html = _page(f"{_TEL}/careers/job-openings?page={page}", what)
        last = max([last, *(int(n) for n in re.findall(r"job-openings\?page=(\d+)", html))])
        jobs = _TEL_JOB.findall(html)
        for block in jobs:
            url, title = _found(r'href="(https://www\.tataelxsi\.com/careers/job-openings/[^"#?]+)"', block), _found(r"<h3>(.*?)</h3>", block)
            offices, *facts = [p.strip() for p in _found(r"<h3>.*?</h3>\s*<p>(.*?)</p>", block).split("|")]
            location = _join(offices.split("/"))
            if not url or not title or url in out or not is_indian(location):
                continue
            out[url] = RawPosting(
                source="site:tataelxsi", external_id=_found(r"<h5>(.*?)</h5>", block) or None, url=url, title=title,
                company="Tata Elxsi", location=location, india_checked=True,
                posted_at=_dated(_found(r"<p>\s*(\d{1,2} [A-Z][a-z]{2} \d{4})\s*</p>", block), "%d %b %Y"),
                description=_join(facts, " | ") or None,
            )
        if not jobs:
            break
        page += 1
    if not out:
        raise DiscoveryError(f"{what}: no openings were found on the page (it may have changed).")
    return list(out.values())


SITES: dict[str, CareersPage] = {
    "deshaw": CareersPage("D. E. Shaw India", f"{_DESHAW}/careers", fetch_deshaw),
    "tataelxsi": CareersPage("Tata Elxsi", f"{_TEL}/careers/job-openings", fetch_tataelxsi),
    "mediatek": CareersPage("MediaTek", f"{_MTK}/en/jobs", fetch_mediatek),
    "makemytrip": CareersPage("MakeMyTrip", f"{_MMT}/prod/jobs", fetch_makemytrip),
}


def fetch_site(key: str, company: str | None = None) -> list[RawPosting]:
    if key not in SITES:
        raise DiscoveryError(f"Unknown careers page '{key}'.")
    return SITES[key].fetch()
