"""Job-search APIs and feeds: Adzuna, Jooble, JSearch, SerpApi, Himalayas (remote), Hacker News "Who is hiring?" and RSS/Atom."""

import re
from collections.abc import Callable
from datetime import datetime, timedelta
from functools import partial
from typing import Any
from urllib.parse import urlsplit

import httpx

from ...blocked_sites import blocked_host, hands_off
from ...clock import utcnow
from ...config import get_settings
from ...job_pages import host_of, is_companys, takes_applications
from ...textutil import html_to_text, norm_company, parse_iso, strip_tags
from ..pay import make_pay, parse_pay, period_from
from .base import (
    DiscoveryError,
    PartialResults,
    RawPosting,
    SearchTerms,
    _epoch,
    _json,
    _text,
    feed_date,
    is_indian,
    parse_xml,
    xml_text,
)
from .plans import JSEARCH, SERPAPI, Plan
from .polite import client, get_json
from .safe import safe_get

# What a job board adds to the end of a title: "… | Details, Apply Link - JobInsider.in", "… — Apply Now".
_APPLY_TAIL = re.compile(r"\s*(?:[|\u2013\u2014]|\s-\s)[^|\u2013\u2014]*\bapply (?:now|link|online|here)\b.*$", re.I)


def _ad(source: str, title: str | None, company: str | None, place: str | None, text: str | None, **more: Any) -> RawPosting:
    """An ad from a search API, whose texts come with bits of HTML."""
    title = _APPLY_TAIL.sub("", strip_tags(title))
    return RawPosting(source, title, strip_tags(company), strip_tags(place) or None, description=strip_tags(text), **more)


def _in_turn(plan: Plan, search: Callable[[int], list[RawPosting]]) -> list[RawPosting]:
    """This check's searches, one after the other, each given its number this month. One that isn't answered is passed over;
    a second one ends it, and so does a refusal (a wrong key, a used-up plan). What was found by then is kept."""
    found: dict[tuple, RawPosting] = {}
    unanswered: list[httpx.HTTPError] = []
    refusal = ""
    for n in plan.searches():
        try:
            for raw in search(n):
                found.setdefault((raw.title, raw.company, raw.location), raw)  # several searches list the same job
        except httpx.HTTPError as e:
            unanswered.append(e)
            if len(unanswered) == 2:
                break
        except DiscoveryError as e:
            if not found:
                raise
            refusal = str(e)
            break
    if unanswered and not found:
        raise unanswered[-1]
    if refusal or unanswered:
        raise PartialResults(refusal or ("One search wasn't answered." if len(unanswered) == 1 else
                                         "Two searches weren't answered, so the rest wait for the next check."), list(found.values()))
    return list(found.values())


# ------------------------------------------------------------------ Adzuna
def fetch_adzuna(terms: SearchTerms) -> list[RawPosting]:
    s = get_settings()
    if not (s.adzuna_app_id and s.adzuna_app_key):
        return []
    out: list[RawPosting] = []
    with client() as c:
        for role in terms.queries[:3]:
            for place in (terms.places or [""])[:2]:  # at most 6 calls per run: well inside the free quota
                params: dict[str, str | int] = {
                    "app_id": s.adzuna_app_id,
                    "app_key": s.adzuna_app_key,
                    "what": role,
                    "results_per_page": 30,
                    "max_days_old": 7,
                    "sort_by": "date",
                    "content-type": "application/json",
                }
                if place:
                    params["where"] = place
                r = c.get("https://api.adzuna.com/v1/api/jobs/in/search/1", params=params)
                if r.status_code in (401, 403):
                    raise DiscoveryError("Adzuna rejected the API key (check ADZUNA_APP_ID / ADZUNA_APP_KEY).")
                for j in _json(r, "Adzuna").get("results", []):
                    predicted = str(j.get("salary_is_predicted") or "0") == "1"
                    pay = make_pay(j.get("salary_min"), j.get("salary_max"), "INR", "year",
                                   source="adzuna" if predicted else "posting", confidence="low" if predicted else "high",
                                   note="Adzuna's estimate (the ad states no salary)" if predicted else "Stated in the ad")
                    out.append(_ad(
                        "adzuna", j.get("title"), (j.get("company") or {}).get("display_name"),
                        (j.get("location") or {}).get("display_name"), j.get("description"), external_id=str(j.get("id") or ""),
                        url=j.get("redirect_url"), posted_at=parse_iso(j.get("created")), india_checked=True, pay=pay,
                    ))
    return out


# ------------------------------------------------------------------ Jooble
_jooble_host: str | None = None  # the host that accepted the key, remembered between checks


def fetch_jooble(terms: SearchTerms) -> list[RawPosting]:
    global _jooble_host
    s = get_settings()
    if not s.jooble_api_key:
        return []
    out: list[RawPosting] = []
    with client() as c:

        def call(host: str, body: dict) -> httpx.Response:
            return c.post(f"https://{host}/api/{s.jooble_api_key}", json=body, headers={"Content-Type": "application/json"})

        for role in terms.queries[:3]:
            for place in (terms.places or ["India"])[:2]:  # ≤6 calls per run; the free key allows 100 a day
                body = {"keywords": role, "location": place, "page": 1}
                if _jooble_host:
                    r = call(_jooble_host, body)
                else:
                    # Keys are issued per country site; try the configured host, then the India one.
                    for host in dict.fromkeys([s.jooble_host, "in.jooble.org", "jooble.org"]):
                        r = call(host, body)
                        if r.status_code not in (401, 403, 404):
                            _jooble_host = host
                            break
                if r.status_code in (401, 403):
                    raise DiscoveryError(
                        "Jooble rejected the API key (JOOBLE_API_KEY). Keys are per country: get an India key at "
                        "in.jooble.org/api/about."
                    )
                if r.status_code == 429:
                    raise DiscoveryError("Jooble's daily limit is used up; it resets at midnight UTC.")
                for j in _json(r, "Jooble").get("jobs") or []:
                    out.append(_ad(
                        "jooble", j.get("title"), j.get("company"), j.get("location"), j.get("snippet"),
                        external_id=str(j.get("id") or ""), url=j.get("link"), posted_at=parse_iso(j.get("updated")),
                        india_checked=True, pay=parse_pay(strip_tags(j.get("salary")), assume_pay=True),
                    ))
    return out


# ------------------------------------------------------------------ JSearch (Google for Jobs, via OpenWeb Ninja)
def _jsearch(query: str) -> list[dict[str, Any]]:
    """One search in India for jobs posted this past month: the raw job objects."""
    with client() as c:
        r = c.get(
            "https://api.openwebninja.com/jsearch/search-v2",
            params={"query": query, "country": "in", "date_posted": "month", "num_pages": 1},
            headers={"x-api-key": get_settings().jsearch_api_key or ""},
        )
    if r.status_code in (401, 403):
        raise DiscoveryError("JSearch rejected the API key (JSEARCH_API_KEY), or its plan has run out.")
    if r.status_code in (402, 429):
        raise DiscoveryError("JSearch's plan limit is used up for now.")
    return (_json(r, "JSearch").get("data") or {}).get("jobs") or []


def fetch_jsearch(terms: SearchTerms) -> list[RawPosting]:
    """What Google for Jobs lists for your searches, and, every second time, at one company the app can't read (the next one
    each time). It goes through the searches from the end, so it isn't asking what SerpApi just did."""
    if not get_settings().jsearch_api_key or not terms.google:
        return []

    def search(n: int) -> list[RawPosting]:
        if terms.sweep and n % 2 == 0:
            company = terms.sweep[(n // 2 - 1) % len(terms.sweep)]
            role = terms.queries[(n // 2 + utcnow().month) % len(terms.queries)]  # another one each month: a company has its fixed place in it
            found = _jsearch_ads(f"{role} at {company} in India")
            return [raw for raw in found if f" {norm_company(company)} " in f" {norm_company(raw.company)} "]
        return _jsearch_ads(terms.google[-(n // 2 + 1 if terms.sweep else n) % len(terms.google)])

    return _in_turn(JSEARCH, search)


def _jsearch_ads(query: str) -> list[RawPosting]:
    out = []
    for j in _jsearch(query):
        in_india = (j.get("job_country") or "").upper() == "IN"
        # The feed gives no currency: figures count only for jobs in India, where they are rupees.
        pay = make_pay(j.get("job_min_salary"), j.get("job_max_salary"), "INR", period_from(j.get("job_salary_period")),
                       note="Stated in the ad") if in_india else None
        out.append(_ad(
            "jsearch", j.get("job_title"), j.get("employer_name"), j.get("job_location"), j.get("job_description"),
            external_id=str(j.get("job_id") or ""),
            url=_best_apply_link([x for x in (j.get("job_apply_link"), *(o.get("apply_link") for o in j.get("apply_options") or [])) if x],
                                 j.get("employer_name")),
            posted_at=parse_iso(j.get("job_posted_at_datetime_utc")), india_checked=in_india, pay=pay,
        ))
    return out


def google_lookup(title: str, company: str, location: str | None) -> list[dict[str, Any]]:
    """One JSearch search for one job: what Google for Jobs lists for "title at company" in India. Spends one search
    from this month's plan, only when you ask. Returns the raw job objects."""
    if not get_settings().jsearch_api_key:
        raise DiscoveryError("Add a JSearch key (JSEARCH_API_KEY in backend/.env) to check jobs on Google.")
    if JSEARCH.spend(automatic=False) is None:
        raise DiscoveryError(f"This month's {JSEARCH.a_month} JSearch searches are used up; they start again on the 1st.")
    # Google knows "Noida" and "Hyderabad", not LinkedIn's "Noida (On-site)" and "Greater Hyderabad Area".
    where = " ".join(re.sub(r"\([^)]*\)|\b(?:greater|metropolitan|area|region)\b", " ", (location or "").split(",")[0], flags=re.I).split())
    return _jsearch(f"{title.replace('_', ' ')} at {company} in {where or 'India'}")


# ------------------------------------------------------------------ SerpApi (Google Jobs, free plan)
_AGO = re.compile(r"(\d+)\+?\s*(hour|day|week|month)s?\s+ago", re.I)
_AGO_UNIT = {"hour": 3600, "day": 86400, "week": 7 * 86400, "month": 30 * 86400}


def _posted_ago(text: str | None) -> datetime | None:
    """Google Jobs says how long ago a job was posted ("4 days ago"); the date is worked out from that."""
    m = _AGO.search(text or "")
    return utcnow() - timedelta(seconds=int(m.group(1)) * _AGO_UNIT[m.group(2).lower()]) if m else None


def _best_apply_link(links: list[str], company: str | None, fallback: str | None = None) -> str | None:
    """Google lists several places to apply for one job. The company's own page or its hiring platform comes first, then a page
    that names the company and may be read (originals.py finds the way from there), then the rest as Google has them. The sites
    the app never reads (LinkedIn and the others) come last. Google can mix in another company's job of the same title, so a
    page that doesn't name the company never passes the one Google put first."""
    name = "".join(norm_company(company).split())

    def rank(link: str) -> int:
        host, named = host_of(link), len(name) > 2 and name in re.sub(r"[^a-z0-9]", "", link.lower())
        if blocked_host(host):
            return 3
        if is_companys(host, company) or (named and takes_applications(link, company)):
            return 0
        return 1 if named and not hands_off(host) else 2

    return min(links, key=rank, default=fallback)


def fetch_serpapi(terms: SearchTerms) -> list[RawPosting]:
    """What Google Jobs lists in India for your searches (the next few each check), within the free plan. Google Jobs
    gathers company careers pages, including the ones that turn this app away, so this reads them the way a person
    searching Google would see them. Needs SERPAPI_API_KEY."""
    if not get_settings().serpapi_api_key or not terms.google:
        return []
    return _in_turn(SERPAPI, lambda n: _serpapi_ads(terms.google[(n - 1) % len(terms.google)]))


def _serpapi_ads(query: str) -> list[RawPosting]:
    with client() as c:
        r = c.get(
            "https://serpapi.com/search",
            params={"engine": "google_jobs", "q": query, "google_domain": "google.co.in", "gl": "in", "hl": "en",
                    "api_key": get_settings().serpapi_api_key or ""},
        )
    if r.status_code in (401, 403):
        raise DiscoveryError("SerpApi rejected the API key (SERPAPI_API_KEY).")
    if r.status_code == 429:
        raise DiscoveryError("SerpApi's plan limit is used up; it will be retried on the next check.")
    data = _json(r, "SerpApi")
    if data.get("error") and not data.get("jobs_results"):
        # "Google hasn't returned any results for this query." is an empty answer, not a failure.
        if "hasn't returned any results" in str(data["error"]).lower():
            return []
        raise DiscoveryError(f"SerpApi: {strip_tags(str(data['error']))[:160]}")
    out: list[RawPosting] = []
    for j in data.get("jobs_results") or []:
        extras = j.get("detected_extensions") or {}
        # india_checked stays False: the search asks for India, but each job's own place decides
        out.append(_ad(
            "serpapi", j.get("title"), j.get("company_name"), j.get("location"), j.get("description"),
            external_id=str(j.get("job_id") or ""),
            url=_best_apply_link([o["link"] for o in j.get("apply_options") or [] if o.get("link")], j.get("company_name"), j.get("share_link")),
            posted_at=_posted_ago(extras.get("posted_at")), pay=parse_pay(strip_tags(extras.get("salary")), assume_pay=True),
        ))
    return [p for p in out if p.title and p.url and is_indian(p.location)]


# ------------------------------------------------------------------ Himalayas (remote jobs)
def fetch_himalayas(terms: SearchTerms) -> list[RawPosting]:
    """Remote jobs open to candidates in India. Himalayas' terms: link to its listing and credit it."""
    found: dict[str, dict] = {}
    with client() as c:
        for q in terms.queries[:3]:
            params: dict[str, Any] = {"q": q, "sort": "recent"}
            if terms.india:
                params["country"] = "IN"
            r = c.get("https://himalayas.app/jobs/api/search", params=params)
            for j in _json(r, "Himalayas").get("jobs") or []:
                found.setdefault(str(j.get("guid") or j.get("applicationLink") or j.get("title")), j)
    out = []
    for gid, j in found.items():
        restr = j.get("locationRestrictions") or []
        names = [(x.get("name") if isinstance(x, dict) else str(x)) or "" for x in restr]
        codes = [(x.get("alpha2") or "").upper() for x in restr if isinstance(x, dict)]
        if restr and "IN" not in codes and not any(n.lower() == "india" for n in names):
            continue  # not open to people in India
        out.append(
            RawPosting(
                source="himalayas",
                external_id=gid[:120],
                url=j.get("applicationLink") or j.get("guid"),
                title=j.get("title") or "",
                company=j.get("companyName") or "",
                location="Remote (" + (", ".join(n for n in names[:3] if n) or "worldwide") + ")",
                description=partial(_text, j.get("description") or j.get("excerpt")),
                posted_at=_epoch(j.get("pubDate")),
                india_checked=True,
                pay=make_pay(j.get("minSalary"), j.get("maxSalary"), j.get("currency") or "USD",
                             {"annual": "year", "monthly": "month", "weekly": "week", "hourly": "hour"}.get(
                                 (j.get("salaryPeriod") or "annual").lower()),
                             note="Stated in the posting (Himalayas)"),
            )
        )
    return out


# ------------------------------------------------------------------ Hacker News "Who is hiring?"
_ROLE_WORDS = re.compile(
    r"engineer|developer|scien|\bml\b|machine learning|\bai\b|data|software|backend|frontend|full.?stack|devops|"
    r"\bsre\b|intern|research|firmware|embedded|mobile|android|ios",
    re.I,
)
_URLISH = re.compile(r"^(?:https?://|www\.)|^[\w.-]+\.(?:com|io|ai|co|dev|org|net|app|in|so|xyz|tech)(?:/\S*)?$", re.I)
_REMOTE_ELSEWHERE = re.compile(
    r"remote\s*\((?:us|usa|u\.s\.|eu|europe|uk|canada|americas|emea)[^)]*\)|\b(?:us|usa|eu|uk)[- ]only\b|"
    r"must (?:be|live) (?:in|based in) (?:the )?(?:us|usa|u\.s\.|europe|eu|uk|canada)",
    re.I,
)


def fetch_hn(terms: SearchTerms) -> list[RawPosting]:
    def hits(search: str, tags: str, most: int) -> list[dict]:
        return get_json(f"https://hn.algolia.com/api/v1/{search}", "Hacker News", params={"tags": tags, "hitsPerPage": most}).get("hits") or []

    threads = hits("search_by_date", "story,author_whoishiring", 10)
    thread = next((str(h.get("objectID")) for h in threads if "who is hiring" in (h.get("title") or "").lower()), None)
    out = []
    for h in hits("search", f"comment,story_{thread}", 1000) if thread else []:
        if str(h.get("parent_id")) != thread:
            continue  # replies, not job posts
        text = html_to_text(h.get("comment_text"))
        parts = [p.strip() for p in re.split(r"\s+\|\s+", text.split("\n", 1)[0]) if p.strip()]
        if len(parts) < 2:
            continue
        india = is_indian(text)
        remote = bool(re.search(r"\bremote\b", text, re.I)) and not _REMOTE_ELSEWHERE.search(text)
        if not (india or (terms.remote_ok and remote)):
            continue
        role = next((p for p in parts[1:] if _ROLE_WORDS.search(p) and not _URLISH.search(p)), None)
        if not role:
            continue
        loc = next((p for p in parts[1:] if is_indian(p) or "remote" in p.lower()), None)
        out.append(
            RawPosting(
                source="hn",
                external_id=str(h.get("objectID")),
                url=f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                title=role[:200],
                company=parts[0][:120],
                location=loc or ("India" if india else "Remote"),
                description=text[:8000],
                posted_at=_epoch(h.get("created_at_i")),
                india_checked=india,
            )
        )
    return out


# ------------------------------------------------------------------ RSS / Atom feeds
_ATOM = "{http://www.w3.org/2005/Atom}"
_TITLE_AT = re.compile(r"^(?P<role>.+?)\s+(?:at|@)\s+(?P<company>[^|–-]+)$", re.I)
_TITLE_COLON = re.compile(r"^(?P<company>[^:]{2,60}):\s+(?P<role>.+)$")


def fetch_rss(url: str) -> list[RawPosting]:
    final, body, _ = safe_get(url, ("xml", "rss", "atom", "text/plain"))
    root = parse_xml(body, "That feed")
    host = (urlsplit(final).hostname or "feed").removeprefix("www.")
    items = root.findall(".//item") or root.findall(f".//{_ATOM}entry")
    out = []
    for it in items[:200]:
        t = partial(xml_text, it)
        atom_link = it.find(f"{_ATOM}link")
        link = t("link") or (atom_link.get("href", "") if atom_link is not None else "")
        desc = t("description") or t(f"{_ATOM}summary") or t(f"{_ATOM}content")
        company = t("{http://purl.org/dc/elements/1.1/}creator") or t("author") or t(f"{_ATOM}author/{_ATOM}name")
        role = t("title") or t(f"{_ATOM}title")
        m = _TITLE_AT.match(role) or _TITLE_COLON.match(role)
        if m:
            role, company = m.group("role").strip(), company or m.group("company").strip()
        if not role:
            continue
        out.append(
            RawPosting(
                source=f"rss:{host}",
                external_id=(t("guid") or t(f"{_ATOM}id") or link)[:120] or None,
                url=link or None,
                title=role[:300],
                company=company[:200],
                description=partial(_text, desc),
                posted_at=feed_date(t("pubDate") or t(f"{_ATOM}updated") or t(f"{_ATOM}published")),
            )
        )
    return out


