"""Where openings come from. The full list, with what isn't read and why, is services/registry.py.

* Company career sites, read through the public job-listing APIs that hiring platforms publish for
  careers pages (tokens.PLATFORMS): Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee, Personio,
  Breezy HR, Teamtailor, Rippling, Workday, Eightfold (Microsoft), Oracle, Jibe, Radancy and Amazon's own site.
* Job-search APIs: Adzuna, Jooble, JSearch and SerpApi (both Google for Jobs) and, with a token, Apify's careers-site job database.
* Feeds: Himalayas, Remote OK, Jobicy, We Work Remotely and Arbeitnow (remote jobs), the monthly Hacker News
  "Who is hiring?" thread, and any RSS/Atom job feed you add.

Every fetcher returns RawPosting objects; filtering, scoring and storage live in discovery.py.

Never fetched: LinkedIn, Naukri, Indeed, Glassdoor (NO_FETCH in app/blocked_sites.py; the HTTP client refuses them)
and the other boards whose terms forbid automated access. Their job-alert emails reach the app through Gmail sync instead.

Every request goes through `polite.client()`, which keeps the rules itself: pages on careers websites are only read
when the site's robots.txt allows it, requests to one host are spaced out (honouring Crawl-delay), a 429 is waited out
once and then the site is left alone for a while, a bot check leaves it alone for hours, and connections go only to
public internet addresses.

The code is split by source: base (shared types and helpers), polite (robots.txt, pacing, the HTTP client), safe
(fetching links you paste), one module per hiring platform, boards (job-search APIs and feeds), remote_boards
(remote-job feeds), apify, plans (how much of a search API's monthly plan is left), tokens (the platform table; naming and fetching a source), lookup ("is this job still
open?") and find (title searches).

This package exports the public API below. Anything with a leading underscore is private to its module: import
the module (`from app.services.sources import polite`) to reach it in tests. Settings that tests change live in
their module too: polite.transport, polite.MIN_INTERVAL, polite._resolve.
"""

from . import (
    amazon,
    apify,
    ashby,
    base,
    boards,
    breezy,
    careers_pages,
    eightfold,
    find,
    greenhouse,
    jibe,
    lever,
    lookup,
    oracle,
    personio,
    plans,
    polite,
    radancy,
    recruitee,
    remote_boards,
    rippling,
    safe,
    smartrecruiters,
    teamtailor,
    tokens,
    workable,
    workday,
    zohorecruit,
)
from .amazon import fetch_amazon
from .apify import fetch_apify
from .ashby import fetch_ashby
from .base import (
    NO_FETCH,
    UA,
    BlockedSite,
    BoardNotFound,
    BotCheck,
    DiscoveryError,
    PartialResults,
    RawPosting,
    RobotsDisallowed,
    RobotsUnavailable,
    SearchTerms,
    SlowDown,
    blocked_host,
    is_indian,
)
from .boards import (
    fetch_adzuna,
    fetch_himalayas,
    fetch_hn,
    fetch_jooble,
    fetch_jsearch,
    fetch_rss,
    fetch_serpapi,
    google_lookup,
)
from .breezy import fetch_breezy
from .eightfold import eightfold_host, fetch_eightfold
from .find import SEARCHABLE, find_by_title
from .greenhouse import fetch_greenhouse
from .jibe import fetch_jibe
from .lever import fetch_lever
from .lookup import CHECKS, lookup_resting, still_open
from .oracle import fetch_oracle
from .personio import fetch_personio
from .polite import (
    facet_snapshot,
    load_facets,
    load_waits,
    reset_politeness,
    robots_rules,
    wait_snapshot,
)
from .radancy import fetch_radancy
from .recruitee import fetch_recruitee
from .remote_boards import fetch_arbeitnow, fetch_jobicy, fetch_remoteok, fetch_wwr
from .rippling import fetch_rippling
from .safe import safe_get
from .smartrecruiters import fetch_smartrecruiters
from .teamtailor import fetch_teamtailor
from .tokens import PLATFORMS, Platform, board_label, careers_page, detect, fetch_token, parse_source, platform_name
from .workable import fetch_workable
from .workday import fetch_workday, workday_site

__all__ = [
    # modules
    "amazon", "apify", "ashby", "base", "boards", "breezy", "eightfold", "find", "greenhouse", "jibe", "lever", "lookup",
    "careers_pages", "oracle", "personio", "plans", "polite", "radancy", "recruitee", "remote_boards", "rippling", "safe", "smartrecruiters",
    "teamtailor", "tokens", "workable", "workday", "zohorecruit",
    # shared types, errors and rules
    "NO_FETCH", "UA", "BoardNotFound", "BotCheck", "DiscoveryError", "PartialResults", "RawPosting",
    "RobotsDisallowed", "RobotsUnavailable", "SearchTerms", "SlowDown", "BlockedSite", "blocked_host", "is_indian",
    # one fetcher per platform or board
    "fetch_adzuna", "fetch_amazon", "fetch_apify", "fetch_arbeitnow", "fetch_jobicy", "fetch_remoteok", "fetch_wwr", "fetch_ashby", "fetch_eightfold", "fetch_greenhouse", "fetch_himalayas",
    "fetch_hn", "fetch_jibe", "fetch_jooble", "fetch_jsearch", "fetch_serpapi", "google_lookup", "fetch_lever", "fetch_oracle", "fetch_radancy", "fetch_rss",
    "fetch_smartrecruiters", "fetch_workable", "fetch_workday", "fetch_breezy", "fetch_personio", "fetch_recruitee",
    "fetch_rippling", "fetch_teamtailor",
    # naming and reading a source
    "PLATFORMS", "Platform", "board_label", "careers_page", "detect", "eightfold_host", "fetch_token", "parse_source",
    "platform_name",
    "workday_site",
    # politeness: robots.txt, pacing, India filters
    "facet_snapshot", "load_facets", "load_waits", "reset_politeness", "robots_rules",
    "wait_snapshot",
    # fetching links you paste; is this job still open; title searches
    "safe_get", "CHECKS", "lookup_resting", "still_open", "SEARCHABLE", "find_by_title",
]
