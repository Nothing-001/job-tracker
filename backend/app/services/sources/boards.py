"""Job-search APIs and feeds: Adzuna, Jooble, JSearch, SerpApi, Himalayas (remote), Hacker News "Who is hiring?" and RSS/Atom."""

import json
import re
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from ...blocked_sites import blocked_host
from ...config import get_settings
from ...textutil import html_to_text, norm_company, parse_iso, strip_tags
from ..pay import make_pay, parse_pay
from .base import DiscoveryError, RawPosting, SearchTerms, _epoch, _json, _text, feed_date, is_indian, parse_xml
from .polite import client
from .safe import safe_get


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
                    out.append(
                        RawPosting(
                            source="adzuna",
                            external_id=str(j.get("id") or ""),
                            url=j.get("redirect_url"),
                            title=strip_tags(j.get("title")),
                            company=strip_tags((j.get("company") or {}).get("display_name")),
                            location=strip_tags((j.get("location") or {}).get("display_name")) or None,
                            description=strip_tags(j.get("description")),
                            posted_at=parse_iso(j.get("created")),
                            india_checked=True,
                            pay=pay,
                        )
                    )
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
                    out.append(
                        RawPosting(
                            source="jooble",
                            external_id=str(j.get("id") or ""),
                            url=j.get("link"),
                            title=strip_tags(j.get("title")),
                            company=strip_tags(j.get("company")),
                            location=strip_tags(j.get("location")) or None,
                            description=strip_tags(j.get("snippet")),
                            posted_at=parse_iso(j.get("updated")),
                            india_checked=True,
                            pay=parse_pay(strip_tags(j.get("salary")), assume_pay=True),
                        )
                    )
    return out


# ------------------------------------------------------------------ JSearch (Google for Jobs, via OpenWeb Ninja)
_JSEARCH_MONTHLY_CAP = 190  # the free plan gives 200 searches a month; this leaves a few spare
_JSEARCH_AUTO_LIMIT = 130  # automatic checks stop here, so the last 60 searches stay for Check on Google
_JSEARCH_AUTO_PER_DAY = 3  # and make one search per check, at most 3 checks a day


def _usage_path() -> Path:
    return get_settings().data_path / "jsearch-usage.json"


def _spend(path: Path, cap: int, auto_limit: int, auto_per_day: int, automatic: bool) -> int | None:
    """Count one search against this month's plan, kept in a small file so a restart doesn't forget it.
    Returns how many searches have been made this month (this one included), or None when none is left for this
    use: automatic checks stop early so the button still has searches left."""
    now = datetime.now(UTC)
    month, day = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")
    used = auto_today = 0
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("month") == month:
            used = int(saved.get("used", 0))
            if saved.get("day") == day:
                auto_today = int(saved.get("auto_today", 0))
    except (OSError, ValueError, TypeError):
        pass
    if used >= (auto_limit if automatic else cap):
        return None
    if automatic and auto_today >= auto_per_day:
        return None
    used += 1
    auto_today += 1 if automatic else 0
    try:
        path.write_text(json.dumps({"month": month, "used": used, "day": day, "auto_today": auto_today}), encoding="utf-8")
    except OSError:
        pass
    return used


def _spend_jsearch(automatic: bool) -> int | None:
    return _spend(_usage_path(), _JSEARCH_MONTHLY_CAP, _JSEARCH_AUTO_LIMIT, _JSEARCH_AUTO_PER_DAY, automatic)


def fetch_jsearch(terms: SearchTerms) -> list[RawPosting]:
    s = get_settings()
    if not s.jsearch_api_key:
        return []
    place = (terms.places or [""])[0]
    roles = terms.queries[:3]
    out: list[RawPosting] = []
    spent = _spend_jsearch(automatic=True)  # one search per check; the role changes from one check to the next
    if spent is None or not roles:
        return out
    # Every second search looks for one company the app can't read (the next one each time); the others search by role.
    company = terms.sweep[(spent // 2 - 1) % len(terms.sweep)] if terms.sweep and spent % 2 == 0 else None
    role = roles[spent % len(roles)]
    queries = [f"{role} at {company} in India" if company else (f"{role} in {place}" if place else f"{role} in India")]
    with client() as c:
        for query in queries:
            r = c.get(
                "https://api.openwebninja.com/jsearch/search-v2",
                params={"query": query, "country": "in", "date_posted": "week", "num_pages": 1},
                headers={"x-api-key": s.jsearch_api_key},
            )
            if r.status_code in (401, 403):
                raise DiscoveryError("JSearch rejected the API key (JSEARCH_API_KEY), or its plan has run out.")
            if r.status_code in (402, 429):
                raise DiscoveryError("JSearch's plan limit is used up; it will be retried on the next check.")
            data = _json(r, "JSearch").get("data") or {}
            for j in data.get("jobs") or []:
                if company and norm_company(company) not in norm_company(str(j.get("employer_name") or "")):
                    continue  # a company search keeps only that company's jobs
                in_india = (j.get("job_country") or "").upper() == "IN"
                period = {"HOUR": "hour", "DAY": "day", "WEEK": "week", "MONTH": "month", "YEAR": "year"}.get(
                    str(j.get("job_salary_period") or "").upper()
                )
                # The feed gives no currency: figures count only for jobs in India, where they are rupees.
                pay = (
                    make_pay(j.get("job_min_salary"), j.get("job_max_salary"), "INR", period, note="Stated in the ad")
                    if in_india and period
                    else None
                )
                out.append(
                    RawPosting(
                        source="jsearch",
                        external_id=str(j.get("job_id") or ""),
                        url=j.get("job_apply_link"),
                        title=strip_tags(j.get("job_title")),
                        company=strip_tags(j.get("employer_name")),
                        location=strip_tags(j.get("job_location")) or None,
                        description=strip_tags(j.get("job_description")),
                        posted_at=parse_iso(j.get("job_posted_at_datetime_utc")),
                        india_checked=in_india,
                        pay=pay,
                    )
                )
    return out


def google_lookup(title: str, company: str, location: str | None) -> list[dict[str, Any]]:
    """One JSearch search for one job: what Google for Jobs lists for "title at company" in India. Spends one search
    from this month's plan, only when you ask. Returns the raw job objects."""
    s = get_settings()
    if not s.jsearch_api_key:
        raise DiscoveryError("Add a JSearch key (JSEARCH_API_KEY in backend/.env) to check jobs on Google.")
    if _spend_jsearch(automatic=False) is None:
        raise DiscoveryError("This month's 200 JSearch searches are used up; they start again on the 1st.")
    where = (location or "").split(",")[0].strip()
    query = f"{title} at {company}" + (f" in {where}" if where else " in India")
    with client() as c:
        r = c.get(
            "https://api.openwebninja.com/jsearch/search-v2",
            params={"query": query, "country": "in", "date_posted": "month", "num_pages": 1},
            headers={"x-api-key": s.jsearch_api_key},
        )
    if r.status_code in (401, 403):
        raise DiscoveryError("JSearch rejected the API key (JSEARCH_API_KEY), or its plan has run out.")
    if r.status_code in (402, 429):
        raise DiscoveryError("JSearch's plan limit is used up; try again later.")
    data = _json(r, "JSearch").get("data") or {}
    return [j for j in data.get("jobs") or [] if isinstance(j, dict)]


# ------------------------------------------------------------------ SerpApi (Google Jobs, free plan)
_SERPAPI_MONTHLY_CAP = 240  # the free plan gives 250 searches a month (cached and failed ones don't count)
_SERPAPI_AUTO_PER_DAY = 4  # one search per check, at most 4 checks a day: about 120 a month, the rest stay spare
_AGO = re.compile(r"(\d+)\+?\s*(hour|day|week|month)s?\s+ago", re.I)
_AGO_UNIT = {"hour": 3600, "day": 86400, "week": 7 * 86400, "month": 30 * 86400}


def _serpapi_usage_path() -> Path:
    return get_settings().data_path / "serpapi-usage.json"


def _spend_serpapi() -> int | None:
    return _spend(_serpapi_usage_path(), _SERPAPI_MONTHLY_CAP, _SERPAPI_MONTHLY_CAP, _SERPAPI_AUTO_PER_DAY, True)


def _posted_ago(text: Any) -> datetime | None:
    """Google Jobs says how long ago a job was posted ("4 days ago"); the date is worked out from that."""
    m = _AGO.search(str(text or ""))
    if not m:
        return None
    return datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=int(m.group(1)) * _AGO_UNIT[m.group(2).lower()])


def _best_apply_link(options: list[dict[str, Any]], fallback: str | None) -> str | None:
    """Google lists several places to apply for one job. A link to the employer's own page or a plain job board comes
    first; the sites the app never reads (LinkedIn and the rest) come last, so a later still-open lookup can run."""
    links = [str(o["link"]) for o in options if o.get("link")]
    open_links = [x for x in links if not blocked_host(urlsplit(x).hostname)]
    if open_links or links:
        return (open_links or links)[0]
    return fallback


def fetch_serpapi(terms: SearchTerms) -> list[RawPosting]:
    """What Google Jobs lists in India for one role (the next one each check): one search a check, within the free plan.
    Google Jobs gathers company careers pages, including the ones that turn this app away, so this reads them the way
    a person searching Google would see them. Needs SERPAPI_API_KEY."""
    s = get_settings()
    if not s.serpapi_api_key:
        return []
    roles = terms.queries[:3]
    if not roles:
        return []
    spent = _spend_serpapi()
    if spent is None:
        return []
    place = (terms.places or [""])[0]
    role = roles[spent % len(roles)]
    with client() as c:
        r = c.get(
            "https://serpapi.com/search",
            params={"engine": "google_jobs", "q": f"{role} in {place}" if place else role, "google_domain": "google.co.in",
                    "gl": "in", "hl": "en", "api_key": s.serpapi_api_key},
        )
    if r.status_code in (401, 403):
        raise DiscoveryError("SerpApi rejected the API key (SERPAPI_API_KEY).")
    if r.status_code == 429:
        raise DiscoveryError("SerpApi's plan limit is used up; it will be retried on the next check.")
    data = _json(r, "SerpApi")
    if isinstance(data, dict) and data.get("error") and not data.get("jobs_results"):
        # "Google hasn't returned any results for this query." is an empty answer, not a failure.
        if "hasn't returned any results" in str(data["error"]).lower():
            return []
        raise DiscoveryError(f"SerpApi: {strip_tags(str(data['error']))[:160]}")
    results = data.get("jobs_results") if isinstance(data, dict) else None
    if isinstance(results, dict):  # one page of the docs shows the jobs under a "jobs" key
        results = results.get("jobs")
    out: list[RawPosting] = []
    for j in results or []:
        if not isinstance(j, dict):
            continue
        options = [o for o in j.get("apply_options") or [] if isinstance(o, dict) and o.get("link")]
        link = _best_apply_link(options, j.get("share_link"))
        extras: dict[str, Any] = j["detected_extensions"] if isinstance(j.get("detected_extensions"), dict) else {}
        location = strip_tags(j.get("location")) or None
        out.append(
            RawPosting(
                source="serpapi",
                external_id=str(j.get("job_id") or ""),
                url=link,
                title=strip_tags(j.get("title")),
                company=strip_tags(j.get("company_name")),
                location=location,
                description=strip_tags(j.get("description")),
                posted_at=_posted_ago(extras.get("posted_at")),
                india_checked=False,  # the search asks for India, but each job's own place decides
                pay=parse_pay(strip_tags(extras.get("salary")), assume_pay=True),
            )
        )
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
            if r.status_code == 400 and "country" in params:
                params.pop("country")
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
                description=_text(j.get("description")) or j.get("excerpt") or "",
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
    with client() as c:
        stories = _json(
            c.get("https://hn.algolia.com/api/v1/search_by_date", params={"tags": "story,author_whoishiring", "hitsPerPage": 10}),
            "Hacker News",
        )
        story = next((h for h in stories.get("hits") or [] if "who is hiring" in (h.get("title") or "").lower()), None)
        if not story:
            return []
        sid = str(story.get("objectID"))
        data = _json(
            c.get("https://hn.algolia.com/api/v1/search", params={"tags": f"comment,story_{sid}", "hitsPerPage": 1000}),
            "Hacker News",
        )
    out = []
    for h in data.get("hits") or []:
        if str(h.get("parent_id")) != sid:
            continue  # replies, not job posts
        text, _ = html_to_text(h.get("comment_text") or "")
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
        def t(tag: str, it: ET.Element = it) -> str:
            el = it.find(tag)
            return (el.text or "").strip() if el is not None and el.text else ""

        title = t("title") or t(f"{_ATOM}title")
        link = t("link")
        if not link:
            el = it.find(f"{_ATOM}link")
            link = el.get("href", "") if el is not None else ""
        desc = t("description") or t(f"{_ATOM}summary") or t(f"{_ATOM}content")
        company = t("{http://purl.org/dc/elements/1.1/}creator") or t("author") or t(f"{_ATOM}author/{_ATOM}name")
        role = title
        m = _TITLE_AT.match(title) or _TITLE_COLON.match(title)
        if m:
            role, company = m.group("role").strip(), company or m.group("company").strip()
        if not role:
            continue
        out.append(
            RawPosting(
                source=f"rss:{host}"[:60],
                external_id=(t("guid") or t(f"{_ATOM}id") or link)[:120] or None,
                url=link or None,
                title=role[:300],
                company=company[:200],
                description=_text(desc),
                posted_at=feed_date(t("pubDate") or t(f"{_ATOM}updated") or t(f"{_ATOM}published")),
            )
        )
    return out


