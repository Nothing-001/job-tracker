"""Picking the same job out of what Google for Jobs lists for a search, by company and title."""

from typing import Any

from ..textutil import norm_company, norm_text


def _words(title: str) -> set[str]:
    return {w for w in norm_text(title).split() if len(w) > 1}


def _same_title(a: str, b: str) -> bool:
    """Equal after tidying, or one holds all of the other's words (\"Senior ML Engineer, Noida\" vs \"Senior ML Engineer\")
    with at most two extra words, so \"Engineer\" alone doesn't match every engineering job."""
    x, y = _words(a), _words(b)
    if not x or not y:
        return False
    small, big = (x, y) if len(x) <= len(y) else (y, x)
    return x == y or (len(small) >= 2 and small <= big and len(big) - len(small) <= 2)


def _same_company(a: str, b: str) -> bool:
    x, y = norm_company(a), norm_company(b)
    return bool(x) and bool(y) and (x == y or x in y or y in x)


def same_job_hits(title: str, company: str, jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The listed jobs that are this one, best first (the employer's own link before a job board's)."""
    hits = []
    for j in jobs:
        if _same_company(company, str(j.get("employer_name") or "")) and _same_title(title, str(j.get("job_title") or "")):
            hits.append({
                "title": str(j.get("job_title") or ""),
                "company": str(j.get("employer_name") or ""),
                "location": j.get("job_location") or None,
                "publisher": j.get("job_publisher") or None,
                "link": j.get("job_apply_link") or None,
                "direct": bool(j.get("job_apply_is_direct")),
                "posted": j.get("job_posted_at") or None,
            })
    hits.sort(key=lambda h: not h["direct"])
    return hits[:5]
