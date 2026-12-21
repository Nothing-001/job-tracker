"""Companies' own careers pages, read one by one ("site:<name>").

Their hiring system has no shared public feed, so each has a small reader of its own: it reads only what the
page itself shows or loads for a visitor, through the same polite client as every other source (robots.txt, pacing,
retry on 429, stop on a bot check). A company is added here only after its robots.txt and terms were read and
allow it. A reader lists the whole board or India's part of it, which also tells the closing rules what a job
missing from a check means.
"""

import html as _html
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import quote, quote_plus

from .base import DiscoveryError, RawPosting, SearchTerms, _join, _text, is_indian
from .polite import _send, client

PAGE_HEADERS = {"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"}


@dataclass(frozen=True)
class CareersPage:
    name: str
    careers: str  # the page a person opens
    fetch: Callable[[str, SearchTerms | None], list[RawPosting]]


def _page(url: str, what: str, **kw) -> str:
    with client() as c:
        r = _send(c, "GET", url, headers=PAGE_HEADERS, **kw)
    if r.status_code == 404:
        raise DiscoveryError(f"{what}: its careers page wasn't found (the site may have moved).")
    if r.status_code >= 300:
        raise DiscoveryError(f"{what}: its careers page returned {r.status_code}.")
    return r.content.decode("utf-8", errors="replace")


# ------------------------------------------------------------------ D. E. Shaw India
# Every opening is on the careers page itself, tagged with the office codes of the India offices.
_DESHAW = "https://www.deshawindia.com"
_DESHAW_OFFICES = {"HYD": "Hyderabad", "BLR": "Bengaluru", "GGM": "Gurugram"}
_DESHAW_JOB = re.compile(r'<div class="job" data-job-id="(\d+)">(.*?)(?=<div class="job" data-job-id="|$)', re.S)


def fetch_deshaw(key: str, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "D. E. Shaw India careers"
    page = _page(f"{_DESHAW}/careers", what)
    out = []
    for job_id, block in _DESHAW_JOB.findall(page):
        href = re.search(r'<a [^>]*href="(/careers/[^"#?]+)"', block)
        name = re.search(r'class="job-display-name">(.*?)</span>', block, re.S)
        if not href or not name or "/all-positions-in-" in href.group(1):  # those are category pages, not openings
            continue
        category = re.search(r'class="category">(.*?)</p>', block, re.S)
        offices = re.search(r'class="location">(.*?)</span>', block, re.S)
        summary = re.search(r'class="job-display-name">.*?</span><span>(.*?)</span>', block, re.S)
        places = [_DESHAW_OFFICES.get(code.strip(), code.strip()) for code in _html.unescape(offices.group(1)).split("/")] if offices else []
        out.append(RawPosting(
            source="site:deshaw", external_id=job_id, url=_DESHAW + href.group(1),
            title=_text(_html.unescape(name.group(1))).strip(),
            company="D. E. Shaw India", location=_join(places, "; ") or None,
            description=_join([_text(_html.unescape(category.group(1))) if category else None,
                               _text(_html.unescape(summary.group(1))) if summary else None], "\n\n") or None,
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
        try:
            jobs = json.loads(m.group(1))[0] or []
        except (ValueError, IndexError, TypeError):
            raise DiscoveryError(f"{what}: the page's job data wasn't in the expected form.") from None
        for j in jobs:
            try:
                jid, title = str(j[0]), str(j[1])
                places = [str(loc[0]) for loc in (j[9] or []) if loc and loc[0]]
                stamp = j[12][0] if isinstance(j[12], list) and j[12] else None
                detail = [(x[1] if isinstance(x, list) and len(x) > 1 else "") for x in (j[3], j[4])]
            except (IndexError, TypeError, KeyError):
                continue
            location = _join(places, "; ")
            if jid in found or not title or not is_indian(location):
                continue
            slug = slugs.get(jid)
            found[jid] = RawPosting(
                source="googlecareers:india", external_id=jid, title=title, company="Google", location=location or None,
                url=f"{_GOOGLE}/{jid}" + (f"-{slug}" if slug else ""),
                description="\n\n".join(t for t in (_text(d) for d in detail) if t) or None,
                posted_at=datetime.fromtimestamp(stamp, tz=UTC).replace(tzinfo=None) if isinstance(stamp, int) else None,
                india_checked=True,
            )
    return list(found.values())


# ------------------------------------------------------------------ MakeMyTrip
# Its careers page loads every opening from its own JSON API (/api/jobs), and one job's text from /api/jobDetails.
_MMT = "https://careers.makemytrip.com"


def _mmt_json(path: str, what: str) -> dict:
    with client() as c:
        r = _send(c, "GET", f"{_MMT}{path}", headers={"Accept": "application/json"})
    if r.status_code >= 300:
        raise DiscoveryError(f"{what}: its careers page returned {r.status_code}.")
    try:
        data = r.json()
    except ValueError:
        raise DiscoveryError(f"{what}: its careers page answered with data in an unexpected format.") from None
    return data if isinstance(data, dict) else {}


def _mmt_time(value: str | None) -> datetime | None:
    try:
        return datetime.strptime(value or "", "%d-%m-%Y %H:%M:%S")
    except ValueError:
        return None


def fetch_makemytrip(key: str, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "MakeMyTrip careers"
    jobs = _mmt_json("/api/jobs", what).get("allJobs")
    if not isinstance(jobs, list):
        raise DiscoveryError(f"{what}: its job list wasn't in the expected form (the page may have changed).")
    out = []
    for j in jobs:
        if not isinstance(j, dict) or not j.get("post_on_careers_page") or not j.get("job_id") or not j.get("job_title"):
            continue
        jid, title = str(j["job_id"]), str(j["job_title"]).strip()
        places = [re.sub(r"\s*\(.*?\)\s*$", "", str(x)) for x in (j.get("location") or [])]
        location = _join(places, "; ")
        if (j.get("location_country") or "").strip().lower() != "india" and not is_indian(location):
            continue
        slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-") or "job"

        def details(job_id: str = jid) -> dict:
            data = _mmt_json(f"/api/jobDetails?jobId={quote_plus(job_id)}", what).get("data") or {}
            return {"description": _text(_html.unescape(str(data.get("job_decription") or ""))) or None}

        out.append(RawPosting(
            source="site:makemytrip", external_id=jid, url=f"{_MMT}/opportunity/{jid}/{slug}", title=title,
            company="MakeMyTrip", location=location or None, india_checked=True,
            description=_join([j.get("department"), f"{j['experience_from']}-{j['experience_to']} years"
                               if j.get("experience_to") not in (None, "") else None], "\n") or None,
            posted_at=_mmt_time(j.get("job_created_timestamp")), details=details,
        ))
    return out


# ------------------------------------------------------------------ MediaTek
# Its careers page asks its own tRPC endpoint (job.getJobs) for 100 jobs a page; robots.txt only keeps tools off /strapi/.
_MTK = "https://careers.mediatek.com"
_MTK_PAGE = 100
_MTK_MAX_PAGES = 12


def fetch_mediatek(key: str, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "MediaTek careers"
    out: list[RawPosting] = []
    with client() as c:
        page, pages = 1, 1
        while page <= min(pages, _MTK_MAX_PAGES):
            query = {"0": {"json": {"locales": "en_US", "page": page, "jobQueryInfo": {}, "sortBy": "publishedDate",
                                    "order": "DESC", "limit": _MTK_PAGE,
                                    "filters": {"categorys": [], "workExperiences": [], "locations": [], "programs": []}}}}
            r = _send(c, "GET", f"{_MTK}/api/trpc/job.getJobs?batch=1&input={quote(json.dumps(query, separators=(',', ':')))}",
                      headers={"Accept": "application/json"})
            if r.status_code >= 300:
                raise DiscoveryError(f"{what}: its careers page returned {r.status_code}.")
            try:
                result = r.json()[0]["result"]["data"]["json"]
                jobs, pages = result["jobs"], int(result["pagination"]["total_pages"])
            except (ValueError, KeyError, IndexError, TypeError):
                raise DiscoveryError(f"{what}: its job list wasn't in the expected form (the page may have changed).") from None
            for j in jobs:
                props = j.get("properties") or {}
                place = ((props.get("location") or {}).get("code") or "").strip()
                if not j.get("id") or not j.get("title") or not is_indian(place):
                    continue
                try:
                    posted = datetime.fromisoformat(str(j.get("publishedDate"))).astimezone(UTC).replace(tzinfo=None)
                except ValueError:
                    posted = None
                out.append(RawPosting(
                    source="site:mediatek", external_id=str(j["id"]), url=f"{_MTK}/en/jobs/{j['id']}", title=str(j["title"]).strip(),
                    company="MediaTek", location=place, india_checked=True, posted_at=posted,
                    description=_join([(props.get("category") or {}).get("label"), j.get("description")], "\n\n") or None,
                ))
            page += 1
    return out


# ------------------------------------------------------------------ Tata Elxsi
# The openings are on the careers page itself, eight to a page (?page=N), with the offices, years and degrees.
_TEL = "https://www.tataelxsi.com"
_TEL_JOB = re.compile(r'<div class="jjbcdeo1 [^"]*">(.*?)(?=<div class="jjbcdeo1 |</div>\s*</div>\s*<(?:div|/div|script)|$)', re.S)
_TEL_MAX_PAGES = 40


def _tel_cells(block: str) -> dict[str, str] | None:
    code = re.search(r"<h5>(.*?)</h5>", block, re.S)
    title = re.search(r"<h3>(.*?)</h3>", block, re.S)
    link = re.search(r'href="(https://www\.tataelxsi\.com/careers/job-openings/[^"#?]+)"', block)
    if not (title and link):
        return None
    facts = re.search(r"<h3>.*?</h3>\s*<p>(.*?)</p>", block, re.S)
    posted = re.search(r"<p>\s*(\d{1,2} [A-Z][a-z]{2} \d{4})\s*</p>", block)
    return {"code": _text(code.group(1)).strip() if code else "", "title": _text(_html.unescape(title.group(1))).strip(),
            "url": link.group(1), "facts": _text(_html.unescape(facts.group(1))) if facts else "",
            "posted": posted.group(1) if posted else ""}


def fetch_tataelxsi(key: str, terms: SearchTerms | None = None) -> list[RawPosting]:
    what = "Tata Elxsi careers"
    out: dict[str, RawPosting] = {}
    last = 1
    page = 1
    while page <= min(last, _TEL_MAX_PAGES):
        html = _page(f"{_TEL}/careers/job-openings?page={page}", what)
        last = max([last, *(int(n) for n in re.findall(r"job-openings\?page=(\d+)", html))])
        cells = [c for c in (_tel_cells(b) for b in _TEL_JOB.findall(html)) if c]
        if not cells:
            break
        for c in cells:
            parts = [p.strip() for p in c["facts"].split("|")]
            location = _join([x.strip() for x in parts[0].split("/")], ", ") if parts else ""
            if c["url"] in out or not is_indian(location):
                continue
            try:
                posted = datetime.strptime(c["posted"], "%d %b %Y")
            except ValueError:
                posted = None
            out[c["url"]] = RawPosting(
                source="site:tataelxsi", external_id=c["code"] or None, url=c["url"], title=c["title"], company="Tata Elxsi",
                location=location, india_checked=True, posted_at=posted,
                description=_join(parts[1:], " | ") or None,
            )
        page += 1
    if page == 1 and not out:
        raise DiscoveryError(f"{what}: no openings were found on the page (it may have changed).")
    return list(out.values())


SITES: dict[str, CareersPage] = {
    "deshaw": CareersPage("D. E. Shaw India", f"{_DESHAW}/careers", fetch_deshaw),
    "tataelxsi": CareersPage("Tata Elxsi", f"{_TEL}/careers/job-openings", fetch_tataelxsi),
    "mediatek": CareersPage("MediaTek", f"{_MTK}/en/jobs", fetch_mediatek),
    "makemytrip": CareersPage("MakeMyTrip", f"{_MMT}/prod/jobs", fetch_makemytrip),
}


def fetch_site(key: str, company: str | None = None, terms: SearchTerms | None = None) -> list[RawPosting]:
    site = SITES.get(key)
    if site is None:
        raise DiscoveryError(f"Unknown careers page '{key}'.")
    return site.fetch(key, terms)
