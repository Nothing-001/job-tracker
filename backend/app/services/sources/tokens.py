"""Source tokens like 'lever:cred': reading a pasted careers link, naming a source, fetching by token, and
finding which board system a company uses (detect)."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

import httpx

from .amazon import fetch_amazon
from .ashby import fetch_ashby
from .base import DiscoveryError, RawPosting, RobotsUnavailable, SearchTerms, SlowDown, _title, blocked_host
from .breezy import fetch_breezy
from .careers_pages import SITES, fetch_google_careers, fetch_site
from .eightfold import EIGHTFOLD_HOSTS, eightfold_host, fetch_eightfold
from .greenhouse import fetch_greenhouse
from .jibe import JIBE_JOBS_PATH, fetch_jibe, jibe_host
from .lever import fetch_lever
from .oracle import fetch_oracle, is_oracle_host, oracle_site
from .personio import fetch_personio
from .polite import client
from .radancy import RADANCY_HOSTS, fetch_radancy, radancy_host
from .recruitee import fetch_recruitee
from .rippling import fetch_rippling
from .smartrecruiters import fetch_smartrecruiters
from .teamtailor import fetch_teamtailor
from .workable import fetch_workable
from .workday import fetch_workday, workday_site
from .zohorecruit import ZOHO_OWN_SITES, ZOHO_RECRUIT_SUFFIXES, fetch_zohorecruit, zoho_site

# ------------------------------------------------------------------ hiring platforms
Fetch = Callable[[str, str | None, SearchTerms], list[RawPosting]]


@dataclass(frozen=True)
class Platform:
    """A hiring platform the app reads company boards from. `listing` says what a check sees: "full" (every
    opening on the board, so a job missing from it may be gone) or "search" (what a search returned, so only a
    lookup of the job itself can say it's gone)."""

    name: str
    fetch: Fetch
    careers: Callable[[str], str] | None = None
    listing: str = "full"


PLATFORMS: dict[str, Platform] = {
    "greenhouse": Platform("Greenhouse", lambda k, co, t: fetch_greenhouse(k, co), lambda k: f"https://boards.greenhouse.io/{k}"),
    "lever": Platform("Lever", lambda k, co, t: fetch_lever(k, co), lambda k: f"https://jobs.lever.co/{k}"),
    "ashby": Platform("Ashby", lambda k, co, t: fetch_ashby(k, co), lambda k: f"https://jobs.ashbyhq.com/{k}"),
    "smartrecruiters": Platform("SmartRecruiters", fetch_smartrecruiters, lambda k: f"https://jobs.smartrecruiters.com/{k}",
                                listing="search"),
    "workable": Platform("Workable", lambda k, co, t: fetch_workable(k, co), lambda k: f"https://apply.workable.com/{k}/"),
    "recruitee": Platform("Recruitee", lambda k, co, t: fetch_recruitee(k, co), lambda k: f"https://{k}.recruitee.com/"),
    "personio": Platform("Personio", lambda k, co, t: fetch_personio(k, co), lambda k: f"https://{k}.jobs.personio.de/"),
    "breezy": Platform("Breezy HR", lambda k, co, t: fetch_breezy(k, co), lambda k: f"https://{k}.breezy.hr/"),
    "teamtailor": Platform("Teamtailor", lambda k, co, t: fetch_teamtailor(k, co), lambda k: f"https://{k}.teamtailor.com/jobs"),
    "rippling": Platform("Rippling", lambda k, co, t: fetch_rippling(k, co), lambda k: f"https://ats.rippling.com/{k}/jobs"),
    "workday": Platform("Workday", fetch_workday, lambda k: workday_site(k).careers_url, listing="search"),
    "eightfold": Platform("Careers site", fetch_eightfold, lambda k: f"https://{eightfold_host(k)}/careers?domain={k}",
                          listing="search"),
    "oracle": Platform("Oracle careers site", fetch_oracle, lambda k: oracle_site(k).careers_url, listing="search"),
    "jibe": Platform("Careers site", fetch_jibe,
                     lambda k: f"https://{jibe_host(k)}{JIBE_JOBS_PATH.get(jibe_host(k), '/careers-home/jobs')}?location=India",
                     listing="search"),
    "amazon": Platform("Amazon careers", lambda k, co, t: fetch_amazon(t),
                       lambda k: "https://www.amazon.jobs/en/search?normalized_country_code%5B%5D=IND", listing="search"),
    "radancy": Platform("Careers site", fetch_radancy, lambda k: f"https://{radancy_host(k)}/"),
    "googlecareers": Platform("Google careers", fetch_google_careers,
                              lambda k: "https://www.google.com/about/careers/applications/jobs/results/?location=India",
                              listing="search"),
    "zohorecruit": Platform("Zoho Recruit", lambda k, co, t: fetch_zohorecruit(k, co),
                            lambda k: f"https://{zoho_site(k)[0]}/jobs/{zoho_site(k)[1]}"),
    "site": Platform("Careers page", fetch_site, lambda k: SITES[k].careers if k in SITES else ""),
}
KINDS = (*PLATFORMS, "auto")
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def parse_source(text: str) -> str:
    """Turn a pasted careers link (or 'platform:name') into a source token like 'lever:cred'.

    A bare name ('razorpay') becomes 'auto:razorpay': the app looks for that company on Greenhouse, Lever,
    Ashby, Workable, SmartRecruiters, Recruitee, Breezy and Rippling the first time it checks.
    """
    s = text.strip()
    if not s:
        raise ValueError("Empty source.")
    m = re.match(r"^([a-z]+):(?!//)(.+)$", s)
    if m and m.group(1) in KINDS:
        kind, key = m.group(1), m.group(2).strip()
        if kind == "workday":
            return "workday:" + workday_site(key).key
        if kind == "eightfold":
            eightfold_host(key.lower())
            return f"eightfold:{key.lower()}"
        if kind == "oracle":
            return "oracle:" + oracle_site(key).key
        if kind == "jibe":
            return "jibe:" + jibe_host(key)
        if kind == "radancy":
            return "radancy:" + radancy_host(key)
        if kind == "amazon":
            return "amazon"
        if kind == "googlecareers":
            return "googlecareers:india"
        if kind == "zohorecruit":
            host, page = zoho_site(key)
            return f"zohorecruit:{host}" + ("" if page == "Careers" else f"/{page}")
        if kind == "site":
            if key.lower() not in SITES:
                raise ValueError(f"'{key}' isn't a careers page the app has a reader for.")
            return f"site:{key.lower()}"
        if not _SLUG.match(key):
            raise ValueError(f"'{key}' doesn't look like a {kind} name.")
        return f"{kind}:{key if kind == 'smartrecruiters' else key.lower()}"
    if s.lower() == "amazon":
        return "amazon"
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I) and not re.match(r"^https?://", s, re.I):
        raise ValueError("Only http(s) links work here.")
    if not re.match(r"^https?://", s) and "/" not in s and "." not in s:
        slug = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
        if not slug or not _SLUG.match(slug):
            raise ValueError(f"'{s}' isn't a careers link or company name.")
        return f"auto:{slug}"
    url = s if re.match(r"^https?://", s) else "https://" + s
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    segs = [p for p in parts.path.split("/") if p]
    first = segs[0] if segs else ""
    if host in ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"):
        slug = (parse_qs(parts.query).get("for") or [""])[0] if first == "embed" else first
        if slug and _SLUG.match(slug):
            return f"greenhouse:{slug.lower()}"
    if host in ("jobs.lever.co", "jobs.eu.lever.co") and _SLUG.match(first):
        return f"lever:{first.lower()}"
    if host == "jobs.ashbyhq.com" and _SLUG.match(first):
        return f"ashby:{first.lower()}"
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com") and _SLUG.match(first):
        return f"smartrecruiters:{first}"
    if host == "apply.workable.com" and _SLUG.match(first) and first not in ("api", "j"):
        return f"workable:{first.lower()}"
    if host.endswith(".workable.com") and host.count(".") == 2 and host.split(".")[0] not in ("www", "apply", "jobs"):
        return f"workable:{host.split('.')[0]}"
    if host.endswith(".myworkdayjobs.com") or host.endswith(".myworkdaysite.com"):
        return "workday:" + workday_site(url).key
    if is_oracle_host(host) and "/sites/" in parts.path:
        return "oracle:" + oracle_site(url).key
    if host in ZOHO_OWN_SITES or host.endswith(ZOHO_RECRUIT_SUFFIXES):
        return "zohorecruit:" + zoho_site(url)[0] + ("" if zoho_site(url)[1] == "Careers" else "/" + zoho_site(url)[1])
    if host in ("www.amazon.jobs", "amazon.jobs"):
        return "amazon"
    if host in RADANCY_HOSTS:
        return f"radancy:{host}"
    if host in EIGHTFOLD_HOSTS.values():
        domain = next(d for d, h in EIGHTFOLD_HOSTS.items() if h == host)
        return f"eightfold:{domain}"
    if host.endswith(".eightfold.ai"):
        # Most careers links carry the company's domain; without it, the site's name is the usual guess
        # (stmicroelectronics.eightfold.ai answers for stmicroelectronics.com).
        domain = (parse_qs(parts.query).get("domain") or [""])[0] or f"{host.split('.')[0]}.com"
        eightfold_host(domain.lower())
        return f"eightfold:{domain.lower()}"
    sub = host.split(".")[0]
    for suffix, kind in ((".recruitee.com", "recruitee"), (".jobs.personio.de", "personio"),
                         (".jobs.personio.com", "personio"), (".breezy.hr", "breezy"), (".teamtailor.com", "teamtailor")):
        if host.endswith(suffix) and host.count(".") == suffix.count(".") and _SLUG.match(sub) and sub != "www":
            return f"{kind}:{sub}"
    if host == "ats.rippling.com" and _SLUG.match(first) and first != "api":
        return f"rippling:{first.lower()}"
    if blocked_host(host):
        raise ValueError(f"{host} can't be read automatically; turn on its job-alert emails instead.")
    raise ValueError(
        f"Couldn't tell which hiring platform {host} uses. Open a job on that site and paste the link of the "
        "application page (it often lives on greenhouse.io, lever.co, ashbyhq.com, myworkdayjobs.com, "
        "smartrecruiters.com, workable.com, recruitee.com, personio.de, breezy.hr, teamtailor.com, rippling.com or "
        "oraclecloud.com)."
    )


def board_label(token: str) -> str:
    """Which of a company's boards a token is, for companies with several (a Workday tenant's sites)."""
    kind, _, key = token.partition(":")
    if kind == "workday":
        try:
            return _title(workday_site(key).site)
        except ValueError:
            return key
    return key.rsplit("/", 1)[-1] or kind


def platform_name(token: str) -> str:
    kind = token.split(":", 1)[0]
    if kind == "auto":
        return "auto-detect"
    p = PLATFORMS.get(kind)
    return p.name if p else kind


def careers_page(token: str) -> str | None:
    kind, _, key = token.partition(":")
    p = PLATFORMS.get(kind)
    try:
        return p.careers(key) if p and p.careers else None
    except ValueError:
        return None


def fetch_token(token: str, company: str | None, terms: SearchTerms) -> list[RawPosting]:
    kind, _, key = token.partition(":")
    p = PLATFORMS.get(kind)
    if p is None:
        raise DiscoveryError(f"Unknown source '{token}'.")
    return p.fetch(key, company, terms)


def detect(slug: str) -> str | None:
    """Find which platform hosts a company's job board, given its name as it appears in careers links. None means no
    platform has one. When a platform was too busy to say, and no other has the board, that raises SlowDown instead:
    the caller remembers None for a week."""
    s = slug.strip().lower()
    if not _SLUG.match(s):
        return None
    variants = list(dict.fromkeys([s, s.replace("-", ""), s.replace(" ", "")]))

    # A board only counts when it lists at least one opening: Workable answers any account name with an empty
    # list, and companies that moved on often leave an empty board behind on their old platform.
    def listed(r: httpx.Response, key: str | None) -> bool:
        if r.status_code == 429:
            raise SlowDown(r.request.url.host)
        if r.status_code != 200:
            return False
        data = r.json()
        items = data if key is None else (data.get(key) if isinstance(data, dict) else None)
        return isinstance(items, list) and len(items) > 0

    def greenhouse(c: httpx.Client, v: str) -> str | None:
        return f"greenhouse:{v}" if listed(c.get(f"https://boards-api.greenhouse.io/v1/boards/{v}/jobs"), "jobs") else None

    def lever(c: httpx.Client, v: str) -> str | None:
        r = c.get(f"https://api.lever.co/v0/postings/{v}", params={"mode": "json", "limit": 1})
        return f"lever:{v}" if listed(r, None) else None

    def ashby(c: httpx.Client, v: str) -> str | None:
        return f"ashby:{v}" if listed(c.get(f"https://api.ashbyhq.com/posting-api/job-board/{v}"), "jobs") else None

    def workable(c: httpx.Client, v: str) -> str | None:
        return f"workable:{v}" if listed(c.get(f"https://apply.workable.com/api/v1/widget/accounts/{v}"), "jobs") else None

    def smartrecruiters(c: httpx.Client, v: str) -> str | None:
        for cid in dict.fromkeys([v, v.capitalize()]):
            r = c.get(f"https://api.smartrecruiters.com/v1/companies/{cid}/postings", params={"limit": 1})
            if r.status_code == 429:
                raise SlowDown(r.request.url.host)
            if r.status_code == 200 and int((r.json() or {}).get("totalFound") or 0) > 0:
                return f"smartrecruiters:{cid}"
        return None

    def recruitee(c: httpx.Client, v: str) -> str | None:
        return f"recruitee:{v}" if listed(c.get(f"https://{v}.recruitee.com/api/offers/"), "offers") else None

    def breezy(c: httpx.Client, v: str) -> str | None:
        return f"breezy:{v}" if listed(c.get(f"https://{v}.breezy.hr/json"), None) else None

    def rippling(c: httpx.Client, v: str) -> str | None:
        r = c.get(f"https://ats.rippling.com/api/v2/board/{v}/jobs", params={"page": 0, "pageSize": 1})
        return f"rippling:{v}" if listed(r, "items") else None

    # Network errors propagate (so a flaky connection isn't remembered as "no board found"). An odd response,
    # or a platform whose robots.txt says no, only rules out that one platform.
    busy: DiscoveryError | None = None
    with client() as c:
        for v in variants:
            for probe in (greenhouse, lever, ashby, workable, smartrecruiters, recruitee, breezy, rippling):
                try:
                    found = probe(c, v)
                except (ValueError, TypeError, AttributeError, DiscoveryError) as e:
                    if isinstance(e, SlowDown) or (isinstance(e, RobotsUnavailable) and e.status == 429):
                        busy = e
                    continue
                if found:
                    return found
    if busy:
        raise busy
    return None
