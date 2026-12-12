"""Where openings come from.

* Company career sites, read through the public job-listing APIs that hiring platforms publish for
  careers pages: Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Workday, Eightfold (Microsoft)
  and Amazon's own careers site.
* Job-search APIs and feeds: Adzuna, Jooble, Himalayas (remote), the monthly Hacker News
  "Who is hiring?" thread, and any RSS/Atom job feed you add.

Every fetcher returns RawPosting objects; filtering, scoring and storage live in discovery.py.

Never fetched: LinkedIn, Naukri, Indeed and Glassdoor (their terms forbid automated access). Their
job-alert emails reach the app through Gmail sync instead.

Every request goes through `_polite`: pages on careers websites are only read when the site's robots.txt
allows it, and requests to one host are spaced out (honouring Crawl-delay).

The code is split by source: base (shared types and helpers), polite (robots.txt, pacing, the HTTP client), safe
(fetching links you paste), one module per hiring platform, boards (job-search APIs and feeds) and tokens (naming
and fetching a source). Everything stays importable from here, as `from app.services.sources import fetch_lever`.
Settings that tests change live in their module: polite.transport, polite.MIN_INTERVAL, polite._resolve.
"""

from . import (  # noqa: F401
    amazon,
    ashby,
    base,
    boards,
    eightfold,
    greenhouse,
    jibe,
    lever,
    oracle,
    polite,
    safe,
    smartrecruiters,
    tokens,
    workable,
    workday,
)
from .amazon import fetch_amazon  # noqa: F401
from .ashby import _ashby_pay, fetch_ashby  # noqa: F401
from .base import (  # noqa: F401
    _IN_CODE,
    _INDIAN_RX,
    _US,
    INDIAN_PLACES,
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
    _epoch,
    _join,
    _json,
    _text,
    _title,
    is_indian,
)
from .boards import (  # noqa: F401
    _ATOM,
    _REMOTE_ELSEWHERE,
    _ROLE_WORDS,
    _TITLE_AT,
    _TITLE_COLON,
    _URLISH,
    _feed_date,
    _jooble_host,
    fetch_adzuna,
    fetch_himalayas,
    fetch_hn,
    fetch_jooble,
    fetch_rss,
)
from .eightfold import (  # noqa: F401
    _DOMAIN,
    EIGHTFOLD_HOSTS,
    EIGHTFOLD_V2_PAGE,
    _fetch_eightfold_v2,
    eightfold_host,
    fetch_eightfold,
)
from .find import SEARCHABLE, find_by_title  # noqa: F401
from .greenhouse import fetch_greenhouse  # noqa: F401
from .jibe import _JIBE_HOST, JIBE_JOBS_PATH, JIBE_PAGES, _jibe_date, _jibe_url, fetch_jibe, jibe_host  # noqa: F401
from .lever import fetch_lever  # noqa: F401
from .lookup import CHECKS, still_open  # noqa: F401
from .oracle import (  # noqa: F401
    _ORACLE_HOST,
    _ORACLE_SITE,
    ORACLE_PAGE,
    OracleSite,
    _oracle_date,
    fetch_oracle,
    oracle_site,
)
from .polite import (  # noqa: F401
    _WD_CENTRE,
    _WD_HOST,
    _WD_SITE_HOST,
    COOLDOWN,
    COOLDOWN_MAX,
    DOCUMENTED_APIS,
    FACET_TTL,
    HOST_INTERVALS,
    MAX_CRAWL_DELAY,
    MIN_INTERVAL,
    RETRY_429_DEFAULT,
    RETRY_429_MAX,
    ROBOTS_RETRY,
    ROBOTS_TTL,
    WORKDAY_INTERVAL,
    WORKDAY_PAUSE,
    _check_cooldown,
    _cool_down,
    _cooldown,
    _documented_api,
    _fetch_robots,
    _hold,
    _india_facets,
    _limited,
    _next_slot,
    _pace,
    _pace_guard,
    _pace_key,
    _polite,
    _resolve,
    _retry_after,
    _robots,
    _robots_guard,
    _robots_locks,
    _save_facet,
    _saved_facet,
    _send,
    _workday_host,
    check_host,
    client,
    facet_snapshot,
    load_facets,
    reset_politeness,
    robots_rules,
    transport,
)
from .radancy import RADANCY_HOSTS, fetch_radancy, job_posting_ld, radancy_host  # noqa: F401
from .safe import _safe_get, safe_get  # noqa: F401
from .smartrecruiters import fetch_smartrecruiters  # noqa: F401
from .tokens import (  # noqa: F401
    _SLUG,
    KINDS,
    board_label,
    careers_page,
    detect,
    fetch_token,
    parse_source,
    platform_name,
)
from .workable import fetch_workable  # noqa: F401
from .workday import (  # noqa: F401
    _WD_NAME,
    WorkdaySite,
    _workday_country_facet,
    _workday_posted,
    fetch_workday,
    workday_site,
)
