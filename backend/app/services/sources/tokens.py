"""The hiring platforms the app reads, one row each (PLATFORMS), and source tokens like 'lever:cred': naming a source
from a pasted link, fetching by token, and finding which platform a company uses (detect).

A new platform is its reader module, one row here and, if companies can be found on it by name, a line in _PROBES."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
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

_SLUG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


# ------------------------------------------------------------------ what careers links look like
@dataclass(frozen=True)
class Link:
    url: str
    host: str
    path: str
    query: dict[str, list[str]]

    @classmethod
    def of(cls, url: str) -> Link:
        parts = urlsplit(url)
        return cls(url, (parts.hostname or "").lower(), parts.path, parse_qs(parts.query))

    @property
    def first(self) -> str:
        """The first part of its path."""
        return next((p for p in self.path.split("/") if p), "")

    def param(self, name: str) -> str:
        return (self.query.get(name) or [""])[0]


LinkReader = Callable[[Link], str | None]  # the board a link leads to, or None when it isn't this platform's


def _in_path(*hosts: str, never: tuple[str, ...] = (), keep_case: bool = False) -> LinkReader:
    """The board is the first part of the path: jobs.lever.co/cred."""
    def board(link: Link) -> str | None:
        name = link.first
        if link.host not in hosts or name in never or not _SLUG.match(name):
            return None
        return name if keep_case else name.lower()
    return board


def _in_host(*suffixes: str, never: tuple[str, ...] = ("www",)) -> LinkReader:
    """The board is the site's own subdomain: cred.recruitee.com."""
    def board(link: Link) -> str | None:
        name, _, rest = link.host.partition(".")
        return name if f".{rest}" in suffixes and name not in never and _SLUG.match(name) else None
    return board


def _on(*hosts: str, key: str | None = None) -> LinkReader:
    """The site is the board: any page on it will do."""
    return lambda link: (link.host if key is None else key) if link.host in hosts else None


def _greenhouse_board(link: Link) -> str | None:
    if link.host not in ("boards.greenhouse.io", "job-boards.greenhouse.io", "boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"):
        return None
    name = link.param("for") if link.first == "embed" else link.first
    return name.lower() if _SLUG.match(name) else None


def _workable_board(link: Link) -> str | None:
    return _in_path("apply.workable.com", never=("api", "j"))(link) or _in_host(".workable.com", never=("www", "apply", "jobs"))(link)


def _workday_board(link: Link) -> str | None:
    return workday_site(link.url).key if link.host.endswith((".myworkdayjobs.com", ".myworkdaysite.com")) else None


def _oracle_board(link: Link) -> str | None:
    return oracle_site(link.url).key if is_oracle_host(link.host) and "/sites/" in link.path else None


def _eightfold_board(link: Link) -> str | None:
    if own := next((domain for domain, host in EIGHTFOLD_HOSTS.items() if host == link.host), None):
        return own
    if not link.host.endswith(".eightfold.ai"):
        return None
    # Most careers links carry the company's domain; without it, the site's name is the usual guess
    # (stmicroelectronics.eightfold.ai answers for stmicroelectronics.com).
    return _eightfold_key(link.param("domain") or f"{link.host.split('.')[0]}.com")


def _zoho_board(link: Link) -> str | None:
    return _zoho_key(link.url) if link.host in ZOHO_OWN_SITES or link.host.endswith(ZOHO_RECRUIT_SUFFIXES) else None


# ------------------------------------------------------------------ board names that aren't one plain word
def _eightfold_key(domain: str) -> str:
    eightfold_host(domain.lower())  # ValueError when it isn't a company's domain
    return domain.lower()


def _zoho_key(key: str) -> str:
    host, page = zoho_site(key)
    return host if page == "Careers" else f"{host}/{page}"


def _site_key(key: str) -> str:
    if key.lower() not in SITES:
        raise ValueError(f"'{key}' isn't a careers page the app has a reader for.")
    return key.lower()


# ------------------------------------------------------------------ hiring platforms
Fetch = Callable[[str, str | None, SearchTerms], list[RawPosting]]


@dataclass(frozen=True)
class Platform:
    """All there is to say about a hiring platform whose company boards the app reads. `listing` says what a check
    sees: "full" (every opening on the board, so a job missing from it may be gone) or "search" (what a search
    returned, so only a lookup of the job itself can say it's gone)."""

    name: str
    fetch: Fetch
    careers: Callable[[str], str] | None = None  # the page people see, for a board
    listing: str = "full"
    board: LinkReader = lambda link: None  # which board a pasted link leads to
    key: Callable[[str], str] | None = None  # how a board's name is written, when it isn't one plain word
    case_matters: bool = False  # Acme and acme are different boards


PLATFORMS: dict[str, Platform] = {
    "greenhouse": Platform("Greenhouse", lambda k, co, t: fetch_greenhouse(k, co), lambda k: f"https://boards.greenhouse.io/{k}",
                           board=_greenhouse_board),
    "lever": Platform("Lever", lambda k, co, t: fetch_lever(k, co), lambda k: f"https://jobs.lever.co/{k}",
                      board=_in_path("jobs.lever.co", "jobs.eu.lever.co")),
    "ashby": Platform("Ashby", lambda k, co, t: fetch_ashby(k, co), lambda k: f"https://jobs.ashbyhq.com/{k}",
                      board=_in_path("jobs.ashbyhq.com")),
    "smartrecruiters": Platform("SmartRecruiters", fetch_smartrecruiters, lambda k: f"https://jobs.smartrecruiters.com/{k}",
                                listing="search", case_matters=True,
                                board=_in_path("jobs.smartrecruiters.com", "careers.smartrecruiters.com", keep_case=True)),
    "workable": Platform("Workable", lambda k, co, t: fetch_workable(k, co), lambda k: f"https://apply.workable.com/{k}/",
                         board=_workable_board),
    "recruitee": Platform("Recruitee", lambda k, co, t: fetch_recruitee(k, co), lambda k: f"https://{k}.recruitee.com/",
                          board=_in_host(".recruitee.com")),
    "personio": Platform("Personio", lambda k, co, t: fetch_personio(k, co), lambda k: f"https://{k}.jobs.personio.de/",
                         board=_in_host(".jobs.personio.de", ".jobs.personio.com")),
    "breezy": Platform("Breezy HR", lambda k, co, t: fetch_breezy(k, co), lambda k: f"https://{k}.breezy.hr/",
                       board=_in_host(".breezy.hr")),
    "teamtailor": Platform("Teamtailor", lambda k, co, t: fetch_teamtailor(k, co), lambda k: f"https://{k}.teamtailor.com/jobs",
                           board=_in_host(".teamtailor.com")),
    "rippling": Platform("Rippling", lambda k, co, t: fetch_rippling(k, co), lambda k: f"https://ats.rippling.com/{k}/jobs",
                         board=_in_path("ats.rippling.com", never=("api",))),
    "workday": Platform("Workday", fetch_workday, lambda k: workday_site(k).careers_url, listing="search",
                        board=_workday_board, key=lambda k: workday_site(k).key),
    "eightfold": Platform("Careers site", fetch_eightfold, lambda k: f"https://{eightfold_host(k)}/careers?domain={k}",
                          listing="search", board=_eightfold_board, key=_eightfold_key),
    "oracle": Platform("Oracle careers site", fetch_oracle, lambda k: oracle_site(k).careers_url, listing="search",
                       board=_oracle_board, key=lambda k: oracle_site(k).key),
    "jibe": Platform("Careers site", fetch_jibe,
                     lambda k: f"https://{jibe_host(k)}{JIBE_JOBS_PATH.get(jibe_host(k), '/careers-home/jobs')}?location=India",
                     listing="search", key=jibe_host),
    "amazon": Platform("Amazon careers", lambda k, co, t: fetch_amazon(t),
                       lambda k: "https://www.amazon.jobs/en/search?normalized_country_code%5B%5D=IND", listing="search",
                       board=_on("www.amazon.jobs", "amazon.jobs", key=""), key=lambda k: ""),  # one site: no name needed
    "radancy": Platform("Careers site", fetch_radancy, lambda k: f"https://{radancy_host(k)}/",
                        board=_on(*RADANCY_HOSTS), key=radancy_host),
    "googlecareers": Platform("Google careers", fetch_google_careers,
                              lambda k: "https://www.google.com/about/careers/applications/jobs/results/?location=India",
                              listing="search", key=lambda k: "india"),
    "zohorecruit": Platform("Zoho Recruit", lambda k, co, t: fetch_zohorecruit(k, co),
                            lambda k: f"https://{zoho_site(k)[0]}/jobs/{zoho_site(k)[1]}", board=_zoho_board, key=_zoho_key),
    "site": Platform("Careers page", fetch_site, lambda k: SITES[k].careers if k in SITES else "", key=_site_key),
}


# ------------------------------------------------------------------ naming a source
def _token(kind: str, key: str) -> str:
    return f"{kind}:{key}" if key else kind


def _clean_token(kind: str, name: str) -> str:
    """'lever', 'Cred' -> 'lever:cred'. auto: is a company whose platform isn't known yet."""
    p = PLATFORMS.get(kind)
    if p and p.key:
        return _token(kind, p.key(name))
    if not _SLUG.match(name):
        raise ValueError(f"'{name}' doesn't look like a {kind} name.")
    return _token(kind, name if p and p.case_matters else name.lower())


def _from_link(url: str) -> str:
    link = Link.of(url)
    for kind, p in PLATFORMS.items():
        if (key := p.board(link)) is not None:
            return _token(kind, key)
    if blocked_host(link.host):
        raise ValueError(f"{link.host} can't be read automatically; turn on its job-alert emails instead.")
    raise ValueError(
        f"Couldn't tell which hiring platform {link.host} uses. Open a job on that site and paste the link of the "
        "application page (it often lives on greenhouse.io, lever.co, ashbyhq.com, myworkdayjobs.com, "
        "smartrecruiters.com, workable.com, recruitee.com, personio.de, breezy.hr, teamtailor.com, rippling.com or "
        "oraclecloud.com)."
    )


def parse_source(text: str) -> str:
    """Turn a pasted careers link (or 'platform:name') into a source token like 'lever:cred'.

    A bare name ('razorpay') becomes 'auto:razorpay': the app looks for that company on the platforms in _PROBES the
    first time it checks.
    """
    s = text.strip()
    if not s:
        raise ValueError("Empty source.")
    m = re.match(r"^([a-z]+):(?!//)(.+)$", s)
    if m and (m[1] in PLATFORMS or m[1] == "auto"):
        return _clean_token(m[1], m[2].strip())
    if s.lower() == "amazon":
        return "amazon"
    is_link = bool(re.match(r"^https?://", s))
    if re.match(r"^[a-z][a-z0-9+.-]*://", s, re.I) and not re.match(r"^https?://", s, re.I):
        raise ValueError("Only http(s) links work here.")
    if is_link or "/" in s or "." in s:
        return _from_link(s if is_link else "https://" + s)
    slug = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    if not _SLUG.match(slug):
        raise ValueError(f"'{s}' isn't a careers link or company name.")
    return f"auto:{slug}"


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


# ------------------------------------------------------------------ finding a company's board by its name
@dataclass(frozen=True)
class _Probe:
    """Asks a platform whether a company has a board there. `openings` picks its jobs, or how many there are, out of
    the answer."""

    url: str
    openings: Callable[[Any], Any]
    params: dict[str, Any] | None = None

    def finds_jobs(self, c: httpx.Client, name: str) -> bool:
        """A board only counts when it lists at least one opening: Workable answers any account name with an empty
        list, and companies that moved on often leave an empty board behind on their old platform."""
        r = c.get(self.url.format(name), params=self.params)
        if r.status_code == 429:
            raise SlowDown(r.request.url.host)
        if r.status_code != 200:
            return False
        found = self.openings(r.json())
        return len(found) > 0 if isinstance(found, list) else int(found or 0) > 0


_PROBES = {
    "greenhouse": _Probe("https://boards-api.greenhouse.io/v1/boards/{}/jobs", lambda d: d.get("jobs")),
    "lever": _Probe("https://api.lever.co/v0/postings/{}", lambda d: d, {"mode": "json", "limit": 1}),
    "ashby": _Probe("https://api.ashbyhq.com/posting-api/job-board/{}", lambda d: d.get("jobs")),
    "workable": _Probe("https://apply.workable.com/api/v1/widget/accounts/{}", lambda d: d.get("jobs")),
    "smartrecruiters": _Probe("https://api.smartrecruiters.com/v1/companies/{}/postings", lambda d: d.get("totalFound"), {"limit": 1}),
    "recruitee": _Probe("https://{}.recruitee.com/api/offers/", lambda d: d.get("offers")),
    "breezy": _Probe("https://{}.breezy.hr/json", lambda d: d),
    "rippling": _Probe("https://ats.rippling.com/api/v2/board/{}/jobs", lambda d: d.get("items"), {"page": 0, "pageSize": 1}),
}


def _likely_boards(name: str) -> Iterator[tuple[str, str]]:
    """Each platform with each way the company may have written its name there."""
    for spelling in dict.fromkeys([name, name.replace("-", "")]):
        for kind in _PROBES:
            yield from ((kind, k) for k in dict.fromkeys([spelling, spelling.capitalize()] if PLATFORMS[kind].case_matters else [spelling]))


def detect(slug: str) -> str | None:
    """Find which platform hosts a company's job board, given its name as it appears in careers links. None means no
    platform has one. When a platform was too busy to say, and no other has the board, that raises SlowDown instead:
    the caller remembers None for a week."""
    s = slug.strip().lower()
    if not _SLUG.match(s):
        return None
    busy: DiscoveryError | None = None
    with client() as c:
        for kind, name in _likely_boards(s):
            # Network errors propagate (so a flaky connection isn't remembered as "no board found"). An odd answer,
            # or a platform whose robots.txt says no, only rules out that one platform.
            try:
                if _PROBES[kind].finds_jobs(c, name):
                    return _token(kind, name)
            except (ValueError, TypeError, AttributeError, DiscoveryError) as e:
                if isinstance(e, SlowDown) or (isinstance(e, RobotsUnavailable) and e.status == 429):
                    busy = e
    if busy:
        raise busy
    return None
