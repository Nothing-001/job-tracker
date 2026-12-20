"""Where openings come from.

* Company career sites, read through the public job-listing APIs that hiring platforms publish for
  careers pages: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Workday, Eightfold (Microsoft),
  Oracle, Jibe, Radancy and Amazon's own careers site.
* Job-search APIs and feeds: Adzuna, Jooble, Himalayas (remote), the monthly Hacker News
  "Who is hiring?" thread, and any RSS/Atom job feed you add.

Every fetcher returns RawPosting objects; filtering, scoring and storage live in discovery.py.

Never fetched: LinkedIn, Naukri, Indeed and Glassdoor (their terms forbid automated access). Their
job-alert emails reach the app through Gmail sync instead.

Every request goes through `polite`: pages on careers websites are only read when the site's robots.txt
allows it, and requests to one host are spaced out (honouring Crawl-delay).

The code is split by source: base (shared types and helpers), polite (robots.txt, pacing, the HTTP client), safe
(fetching links you paste), one module per hiring platform, boards (job-search APIs and feeds), tokens (naming
and fetching a source), lookup ("is this job still open?") and find (title searches).

This package exports the public API below. Anything with a leading underscore is private to its module: import
the module (`from app.services.sources import polite`) to reach it in tests. Settings that tests change live in
their module too: polite.transport, polite.MIN_INTERVAL, polite._resolve.
"""

from . import (
    amazon,
    ashby,
    base,
    boards,
    eightfold,
    find,
    greenhouse,
    jibe,
    lever,
    lookup,
    oracle,
    polite,
    radancy,
    safe,
    smartrecruiters,
    tokens,
    workable,
    workday,
)
from .amazon import fetch_amazon
from .ashby import fetch_ashby
from .base import (
    NO_FETCH,
    UA,
    BoardNotFound,
    BotCheck,
    DiscoveryError,
    PartialResults,
    RawPosting,
    RobotsDisallowed,
    RobotsUnavailable,
    SearchTerms,
    SlowDown,
    is_indian,
)
from .boards import fetch_adzuna, fetch_himalayas, fetch_hn, fetch_jooble, fetch_jsearch, fetch_rss, google_lookup
from .eightfold import eightfold_host, fetch_eightfold
from .find import SEARCHABLE, find_by_title
from .greenhouse import fetch_greenhouse
from .jibe import fetch_jibe
from .lever import fetch_lever
from .lookup import CHECKS, still_open
from .oracle import fetch_oracle
from .polite import RETRY_429_DEFAULT, facet_snapshot, load_facets, reset_politeness, robots_rules
from .radancy import fetch_radancy
from .safe import safe_get
from .smartrecruiters import fetch_smartrecruiters
from .tokens import board_label, careers_page, detect, fetch_token, parse_source, platform_name
from .workable import fetch_workable
from .workday import fetch_workday, workday_site

__all__ = [
    # modules
    "amazon", "ashby", "base", "boards", "eightfold", "find", "greenhouse", "jibe", "lever", "lookup", "oracle",
    "polite", "radancy", "safe", "smartrecruiters", "tokens", "workable", "workday",
    # shared types, errors and rules
    "NO_FETCH", "UA", "BoardNotFound", "BotCheck", "DiscoveryError", "PartialResults", "RawPosting",
    "RobotsDisallowed", "RobotsUnavailable", "SearchTerms", "SlowDown", "is_indian",
    # one fetcher per platform or board
    "fetch_adzuna", "fetch_amazon", "fetch_ashby", "fetch_eightfold", "fetch_greenhouse", "fetch_himalayas",
    "fetch_hn", "fetch_jibe", "fetch_jooble", "fetch_jsearch", "google_lookup", "fetch_lever", "fetch_oracle", "fetch_radancy", "fetch_rss",
    "fetch_smartrecruiters", "fetch_workable", "fetch_workday",
    # naming and reading a source
    "board_label", "careers_page", "detect", "eightfold_host", "fetch_token", "parse_source", "platform_name",
    "workday_site",
    # politeness: robots.txt, pacing, India filters
    "RETRY_429_DEFAULT", "facet_snapshot", "load_facets", "reset_politeness", "robots_rules",
    # fetching links you paste; is this job still open; title searches
    "safe_get", "CHECKS", "still_open", "SEARCHABLE", "find_by_title",
]
