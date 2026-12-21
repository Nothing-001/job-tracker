"""Reading sources for a check: which ones to read, reading each (in parallel), and fetching full descriptions for
the postings worth storing. Every request goes through sources/polite.py."""

import logging
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx

from ..config import get_settings
from ..models import utcnow
from ..user_settings import Preferences
from . import catalog
from . import sources as S
from .filters import wants_all_india
from .matching import Progress
from .registry import BOARDS, BOARDS_BY_ID
from .sources import DiscoveryError, RawPosting, is_indian

log = logging.getLogger("uvicorn.error")

REDETECT_DAYS = 7
DETECT_VERSION = 2  # bump when detection gets stricter, so boards found by the older lookup are checked again
DETAILS_PER_SOURCE = 12
DETAILS_TOTAL = 200


@dataclass
class PlannedSource:
    token: str  # what to fetch: 'lever:cred', 'workday:adobe.wd5/…', 'auto:razorpay', 'adzuna', 'rss:<url>'
    label: str
    company_id: str | None = None
    company: str | None = None  # display name passed to the fetcher


@dataclass
class SourceResult:
    token: str
    label: str
    company_id: str | None
    ok: bool = False
    fetched: int = 0
    kept: int = 0
    error: str | None = None
    seconds: float = 0.0
    resolved: str | None = None  # for auto: tokens, the board that was found ('' = none found)
    # Why a source was left out on purpose rather than failing: "robots" (the site asks automated tools not to
    # read it) or "no_feed" (a listed company with no public job feed; its careers page is linked instead).
    skipped: str | None = None
    note: str | None = None  # read only in part (e.g. rate-limited after the first pages): what happened
    unreachable: bool = False  # no connection, or connected and no answer: the Sources tab counts these, not the words
    dropped: dict[str, int] = field(default_factory=dict)  # openings left out, by filters.DROP_REASONS key

    def drop(self, reason: str) -> None:
        self.dropped[reason] = self.dropped.get(reason, 0) + 1


Fetched = list[tuple[SourceResult, list[RawPosting]]]


# ------------------------------------------------------------------ planning
def search_terms(prefs: Preferences) -> S.SearchTerms:
    places = [x for x in prefs.locations if x.strip() and x.strip().lower() not in ("india", "remote")]
    if wants_all_india(prefs):
        places = []  # search by country, not by your cities: jobs in them rank first when they're shown (matching.py)
    non_remote = [x for x in prefs.locations if x.strip().lower() != "remote"]
    india = all(x.strip().lower() == "india" or is_indian(x) for x in non_remote) if non_remote else True
    queries = list(dict.fromkeys(r.strip() for r in prefs.roles if r.strip()))[:4] or ["software engineer"]
    if prefs.level == "intern" and not any("intern" in q.lower() for q in queries):
        queries = (queries[:3] + ["intern"])[:4]
    return S.SearchTerms(
        queries=queries, places=places, india=india, remote_ok=prefs.remote_ok, sweep=list(catalog.SWEEP_NAMES)
    )


def plan_sources(prefs: Preferences) -> list[PlannedSource]:
    """Every source your settings select, once each: listed companies, career sites you added, search APIs, feeds."""
    s = get_settings()
    plan: list[PlannedSource] = []
    for cid in prefs.companies:
        comp = catalog.BY_ID.get(cid)
        if comp is None:
            continue
        for tok in comp.sources:
            plan.append(PlannedSource(tok, comp.name, comp.id, comp.name))
    for tok in prefs.career_sites:
        comp = catalog.BY_TOKEN.get(tok)
        label = comp.name if comp else (tok.split(":", 1)[1] if ":" in tok else tok)
        plan.append(PlannedSource(tok, label, comp.id if comp else None, comp.name if comp else None))
    plan += [PlannedSource(b.id, b.name) for b in BOARDS if b.planned(prefs, s)]
    for url in prefs.rss_feeds:
        plan.append(PlannedSource(f"rss:{url}", "Feed: " + re.sub(r"^https?://(www\.)?", "", url).split("/")[0]))
    seen: set[str] = set()
    out = []
    for p in plan:
        if p.token not in seen:
            seen.add(p.token)
            out.append(p)
    return out


def has_sources(prefs: Preferences) -> bool:
    return bool(plan_sources(prefs))


# ------------------------------------------------------------------ reading one source
def _recent(iso: str | None, days: int) -> bool:
    try:
        return bool(iso) and utcnow() - datetime.fromisoformat(iso or "") < timedelta(days=days)
    except ValueError:
        return False


class _NoBoard(Exception):
    """An auto: source whose company has no board on any platform the app can read."""


def _fetch_auto(src: PlannedSource, key: str, terms: S.SearchTerms, resolved: dict, res: SourceResult) -> list[RawPosting]:
    """auto:<name>: use the board found last time; look again when it has gone, or has listed nothing for a week.
    When no board was found, look again weekly."""
    cached = resolved.get(src.token) or {}
    if cached.get("v") != DETECT_VERSION:  # found by an older, looser lookup
        cached = {}
    token = cached.get("to") or ""
    if token:
        try:
            raws = S.fetch_token(token, src.company, terms)
            if raws or _recent(cached.get("at"), REDETECT_DAYS):
                return raws
        except S.BoardNotFound:  # the company moved: find where to
            pass
    elif _recent(cached.get("at"), REDETECT_DAYS):
        raise _NoBoard
    found = res.resolved = S.detect(key) or ""
    if not found:
        raise _NoBoard
    return S.fetch_token(found, src.company, terms)


def _read(src: PlannedSource, terms: S.SearchTerms, resolved: dict, res: SourceResult) -> list[RawPosting]:
    kind, _, key = src.token.partition(":")
    if kind == "auto":
        return _fetch_auto(src, key, terms, resolved, res)
    if board := BOARDS_BY_ID.get(kind):
        return board.fetch(terms)
    if kind == "rss":
        return S.fetch_rss(key)
    return S.fetch_token(src.token, src.company, terms)


def fetch_one(src: PlannedSource, terms: S.SearchTerms, resolved: dict) -> tuple[SourceResult, list[RawPosting]]:
    """Read one source. Never raises for the source's own problems: they go in the result, in words for the
    Sources tab."""
    t0 = time.monotonic()
    res = SourceResult(src.token, src.label, src.company_id)
    raws: list[RawPosting] = []
    try:
        raws = _read(src, terms, resolved, res)
        res.ok, res.fetched = True, len(raws)
    except S.PartialResults as e:
        raws = e.raws
        res.ok, res.fetched, res.note = True, len(raws), str(e)
    except _NoBoard:
        if src.company_id:  # a listed company: not a failure, it just has no feed the app can read
            res.skipped = "no_feed"
            res.error = f"{src.label}: no public job feed found, so check its careers page yourself."
        else:
            res.error = (
                f"{src.label}: couldn't find its job board automatically. Paste a link to one of its job postings in "
                "Settings → Job search."
            )
    except S.RobotsDisallowed as e:
        res.skipped, res.error = "robots", str(e)
    except DiscoveryError as e:
        res.error = str(e)
    except httpx.ConnectTimeout:
        res.unreachable = True
        res.error = (f"{src.label}: didn't answer from this network (no connection after "
                     f"{S.polite.CONNECT_TIMEOUT:.0f} seconds). The site may be down or may refuse this connection; "
                     "it's tried again on the next check.")
    except httpx.TimeoutException:
        res.unreachable = True
        res.error = (f"{src.label}: connected but didn't answer in time. The site may be slow or may not answer "
                     "automated readers; it's tried again on the next check.")
    except httpx.HTTPError:
        res.unreachable = True
        res.error = f"{src.label}: couldn't connect."
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("Discovery source %s returned unexpected data: %r", src.token, e)
        res.error = f"{src.label}: returned data in an unexpected format."
    res.seconds = round(time.monotonic() - t0, 1)
    return res, raws


# ------------------------------------------------------------------ reading them all
def fetch_all(plan: list[PlannedSource], terms: S.SearchTerms, resolved: dict, workers: int, progress: Progress) -> Fetched:
    """Read every planned source in parallel, in plan order."""
    results: Fetched = []
    progress(f"Checking {len(plan)} sources", 0, len(plan))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_one, src, terms, resolved) for src in plan]
        for i, f in enumerate(futures, 1):
            results.append(f.result())
            progress(f"Checked {i} of {len(plan)} sources", i, len(plan))
    return results


def remember_boards(results: Fetched, resolved: dict, at_iso: str) -> None:
    """Record the board each auto: source turned out to use ('' for none), so the next check reads it directly."""
    for res, _ in results:
        if res.resolved is not None:
            resolved[res.token] = {"to": res.resolved or None, "at": at_iso, "v": DETECT_VERSION}


def _apply_details(raw: RawPosting) -> None:
    try:
        info = raw.details() if raw.details else {}
    except (DiscoveryError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.info("Couldn't fetch details for %s: %r", raw.url, e)
        return
    if info.get("title"):  # sites whose listing has only a link's words (Radancy) give the exact title here
        raw.title = info["title"]
    if info.get("description"):
        raw.description = info["description"]
    if info.get("location"):
        raw.location = info["location"]
    if info.get("posted_at") and not raw.posted_at:
        raw.posted_at = info["posted_at"]


def read_descriptions(candidates: list[tuple[SourceResult, RawPosting]], workers: int, progress: Progress) -> None:
    """Full descriptions (and exact locations) for postings whose listing lacks them: at most DETAILS_PER_SOURCE
    per source and DETAILS_TOTAL in all, read in parallel."""
    per_source: Counter = Counter()
    todo: list[RawPosting] = []
    for res, raw in candidates:
        if raw.details and not raw.description and per_source[res.token] < DETAILS_PER_SOURCE and len(todo) < DETAILS_TOTAL:
            per_source[res.token] += 1
            todo.append(raw)
    if not todo:
        return
    progress(f"Reading {len(todo)} job descriptions", 0, len(todo))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, _ in enumerate(pool.map(_apply_details, todo), 1):
            if i % 10 == 0 or i == len(todo):
                progress(f"Read {i} of {len(todo)} job descriptions", i, len(todo))
