"""Apify's "Career Site Job Listing API" actor (apify.com/fantastic-jobs/career-site-job-listing-api).

It is a database of jobs that its maker collects from companies' own hiring systems (Greenhouse, Lever, Workday,
Ashby and dozens more), not a live scraper of job boards. That makes it a way to reach companies the app has no
reader or catalog entry for. It's paid per job returned: on Apify's free plan $0.012 a job plus $0.01 a run (its
Store listing, checked 20 Dec 2026). So it's off without a token, stops at `apify_monthly_jobs` a month (counted in
data/apify-usage.json), runs once a day at most, and spreads what's left over the rest of the month.

Apify's other job actors (LinkedIn, Indeed, Glassdoor...) scrape sites whose terms forbid it, so the app doesn't
use them; see the source registry.
"""

import calendar
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ...config import get_settings
from ...textutil import parse_iso
from .base import DiscoveryError, RawPosting, SearchTerms, _join, _json
from .polite import client

ACTOR = "fantastic-jobs~career-site-job-listing-api"
RUN_URL = f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items"
RUN_LIMIT = 200  # most jobs asked for in one run
RUN_TIMEOUT = 300.0  # a synchronous run waits for the actor to finish


def _usage_path() -> Path:
    return get_settings().data_path / "apify-usage.json"


def _usage() -> dict[str, Any]:
    month = datetime.now(UTC).strftime("%Y-%m")
    try:
        saved = json.loads(_usage_path().read_text(encoding="utf-8"))
        if saved.get("month") == month:
            return {"month": month, "jobs": int(saved.get("jobs", 0)), "day": saved.get("day")}
    except (OSError, ValueError, TypeError):
        pass
    return {"month": month, "jobs": 0, "day": None}


def _record(usage: dict[str, Any], jobs: int) -> None:
    usage = {**usage, "jobs": usage["jobs"] + jobs, "day": datetime.now(UTC).strftime("%Y-%m-%d")}
    try:
        _usage_path().write_text(json.dumps(usage), encoding="utf-8")
    except OSError:
        pass


def _run_limit(left: int) -> int:
    """What's left this month, shared over the days left in it (today included), at least 10 a run."""
    now = datetime.now(UTC)
    days_left = calendar.monthrange(now.year, now.month)[1] - now.day + 1
    return min(RUN_LIMIT, left, max(10, -(-left // days_left)))


def jobs_left() -> int:
    return max(0, get_settings().apify_monthly_jobs - _usage()["jobs"])


def _posting(j: dict[str, Any]) -> RawPosting:
    places = j.get("locations_normalized") or [
        _join([(x or {}).get("addressLocality"), (x or {}).get("addressCountry")])
        for x in j.get("locations_derived") or []
    ]
    remote = "Remote" if any("remote" in str(w).lower() for w in j.get("ai_work_arrangement") or []) else None
    return RawPosting(
        source="apify",
        external_id=str(j.get("id") or ""),
        url=j.get("url"),
        title=j.get("title") or "",
        company=j.get("organization") or "",
        location=_join([*(str(p) for p in places if p), remote], "; ") or None,
        description=j.get("description_text") or None,
        posted_at=parse_iso(j.get("date_posted")),
        india_checked=True,  # the run asked for jobs in India
    )


def fetch_apify(terms: SearchTerms) -> list[RawPosting]:
    s = get_settings()
    if not s.apify_token:
        raise DiscoveryError("Add an Apify token (APIFY_TOKEN in backend/.env) to use Apify.")
    usage = _usage()
    left = s.apify_monthly_jobs - usage["jobs"]
    if left < 10:
        raise DiscoveryError(f"This month's {s.apify_monthly_jobs} Apify jobs are used up; they start again on the 1st.")
    if usage["day"] == datetime.now(UTC).strftime("%Y-%m-%d"):
        return []  # already run today; the actor's 24-hour window is covered
    limit = _run_limit(left)
    body = {
        "timeRange": "24h" if usage["jobs"] else "7d",
        "limit": limit,
        "titleSearch": terms.queries,
        "locationSearch": ["India"],
        "descriptionType": "text",
    }
    with client() as c:
        r = c.post(RUN_URL, json=body, headers={"Authorization": f"Bearer {s.apify_token}"}, timeout=RUN_TIMEOUT)
    if r.status_code in (401, 403):
        raise DiscoveryError("Apify rejected the token (APIFY_TOKEN), or the account can't run this actor.")
    if r.status_code == 402:
        raise DiscoveryError("Apify's credit for this month is used up.")
    try:
        data = _json(r, "Apify")
    except DiscoveryError:
        if r.is_success:  # Apify charged for a run whose jobs couldn't be read: count the most it could have cost
            _record(usage, limit)
        raise
    items = [j for j in data if isinstance(j, dict)] if isinstance(data, list) else []
    _record(usage, len(items))
    return [_posting(j) for j in items]
