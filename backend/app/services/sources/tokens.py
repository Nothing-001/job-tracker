"""Source tokens like 'lever:cred': reading a pasted careers link, naming a source, fetching by token, and
finding which board system a company uses (detect)."""

import re
from urllib.parse import parse_qs, urlsplit

import httpx

from .amazon import fetch_amazon
from .ashby import fetch_ashby
from .base import NO_FETCH, DiscoveryError, RawPosting, SearchTerms, _title
from .eightfold import EIGHTFOLD_HOSTS, eightfold_host, fetch_eightfold
from .greenhouse import fetch_greenhouse
from .jibe import JIBE_JOBS_PATH, fetch_jibe, jibe_host
from .lever import fetch_lever
from .oracle import _ORACLE_HOST, fetch_oracle, oracle_site
from .polite import client
from .radancy import RADANCY_HOSTS, fetch_radancy, radancy_host
from .smartrecruiters import fetch_smartrecruiters
from .workable import fetch_workable
from .workday import fetch_workday, workday_site

# ------------------------------------------------------------------ source tokens
KINDS = ("greenhouse", "lever", "ashby", "smartrecruiters", "workable", "workday", "eightfold", "oracle", "jibe", "amazon",
         "radancy", "auto")
_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


def parse_source(text: str) -> str:
    """Turn a pasted careers link (or 'platform:name') into a source token like 'lever:cred'.

    A bare name ('razorpay') becomes 'auto:razorpay': the app looks for that company on Greenhouse, Lever,
    Ashby, Workable and SmartRecruiters the first time it checks.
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
    if _ORACLE_HOST.match(host) and "/sites/" in parts.path:
        return "oracle:" + oracle_site(url).key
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
    if any(host == d or host.endswith("." + d) for d in NO_FETCH):
        raise ValueError(f"{host} can't be read automatically; turn on its job-alert emails instead.")
    raise ValueError(
        f"Couldn't tell which hiring platform {host} uses. Open a job on that site and paste the link of the "
        "application page (it often lives on greenhouse.io, lever.co, ashbyhq.com, myworkdayjobs.com, "
        "smartrecruiters.com, workable.com or oraclecloud.com)."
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
    return {
        "greenhouse": "Greenhouse", "lever": "Lever", "ashby": "Ashby", "smartrecruiters": "SmartRecruiters",
        "workable": "Workable", "workday": "Workday", "eightfold": "Careers site", "oracle": "Oracle careers site",
        "jibe": "Careers site", "amazon": "Amazon careers", "radancy": "Careers site",
        "auto": "auto-detect",
    }.get(kind, kind)


def careers_page(token: str) -> str | None:
    kind, _, key = token.partition(":")
    try:
        return {
            "greenhouse": lambda: f"https://boards.greenhouse.io/{key}",
            "lever": lambda: f"https://jobs.lever.co/{key}",
            "ashby": lambda: f"https://jobs.ashbyhq.com/{key}",
            "smartrecruiters": lambda: f"https://jobs.smartrecruiters.com/{key}",
            "workable": lambda: f"https://apply.workable.com/{key}/",
            "workday": lambda: workday_site(key).careers_url,
            "eightfold": lambda: f"https://{eightfold_host(key)}/careers?domain={key}",
            "oracle": lambda: oracle_site(key).careers_url,
            "jibe": lambda: f"https://{jibe_host(key)}{JIBE_JOBS_PATH.get(jibe_host(key), '/careers-home/jobs')}"
                            "?location=India",
            "amazon": lambda: "https://www.amazon.jobs/en/search?normalized_country_code%5B%5D=IND",
            "radancy": lambda: f"https://{radancy_host(key)}/",
        }[kind]()
    except (KeyError, ValueError):
        return None


def fetch_token(token: str, company: str | None, terms: SearchTerms) -> list[RawPosting]:
    kind, _, key = token.partition(":")
    if kind == "greenhouse":
        return fetch_greenhouse(key, company)
    if kind == "lever":
        return fetch_lever(key, company)
    if kind == "ashby":
        return fetch_ashby(key, company)
    if kind == "smartrecruiters":
        return fetch_smartrecruiters(key, company, terms)
    if kind == "workable":
        return fetch_workable(key, company)
    if kind == "workday":
        return fetch_workday(key, company, terms)
    if kind == "eightfold":
        return fetch_eightfold(key, company, terms)
    if kind == "oracle":
        return fetch_oracle(key, company, terms)
    if kind == "jibe":
        return fetch_jibe(key, company, terms)
    if kind == "amazon":
        return fetch_amazon(terms)
    if kind == "radancy":
        return fetch_radancy(key, company, terms)
    raise DiscoveryError(f"Unknown source '{token}'.")


def detect(slug: str) -> str | None:
    """Find which platform hosts a company's job board, given its name as it appears in careers links."""
    s = slug.strip().lower()
    if not _SLUG.match(s):
        return None
    variants = list(dict.fromkeys([s, s.replace("-", ""), s.replace(" ", "")]))

    # A board only counts when it lists at least one opening: Workable answers any account name with an empty
    # list, and companies that moved on often leave an empty board behind on their old platform.
    def listed(r: httpx.Response, key: str | None) -> bool:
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
            if r.status_code == 200 and int((r.json() or {}).get("totalFound") or 0) > 0:
                return f"smartrecruiters:{cid}"
        return None

    # Network errors propagate (so a flaky connection isn't remembered as "no board found"). An odd response,
    # or a platform whose robots.txt says no, only rules out that one platform.
    with client() as c:
        for v in variants:
            for probe in (greenhouse, lever, ashby, workable, smartrecruiters):
                try:
                    found = probe(c, v)
                except (ValueError, TypeError, AttributeError, DiscoveryError):
                    continue
                if found:
                    return found
    return None
