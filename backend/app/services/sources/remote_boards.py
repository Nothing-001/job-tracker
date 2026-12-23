"""Public remote-job feeds, read only when you allow remote roles. Each asks for a credit and a link back to its
listing, which the app gives (source_labels.py credits them; job links go to their pages).

- RemoteOK: https://remoteok.com/api, the latest ~100 jobs. Terms: link back and name Remote OK as the source.
- Jobicy: https://jobicy.com/api/jobs, filtered to jobs open to India. Terms: credit Jobicy, link to the listing.
- Arbeitnow: https://www.arbeitnow.com/api/job-board-api, remote jobs only (most of the rest are in Germany).
- We Work Remotely: its programming RSS feed.

None of them says when a job closes; jobs they stop listing are left to the "unverified" timer (filters.py).
"""

import re
from functools import partial
from typing import Any

from ..pay import make_pay, period_from
from .base import RawPosting, SearchTerms, _epoch, _text, feed_date, xml_text
from .polite import get_json, get_xml

ROLE_WORDS = re.compile(
    r"engineer|developer|scien|\bml\b|machine learning|\bai\b|data|software|backend|back-end|frontend|front-end|"
    r"full.?stack|devops|\bsre\b|platform|cloud|firmware|embedded|mobile|android|ios|quant|research|security",
    re.I,
)
# Where a remote job may be done from, as these feeds write it: open to people in India, or not.
_OPEN = re.compile(r"^\s*$|worldwide|anywhere|global|\basia\b|apac|asia.?pacific|\bindia\b|south asia", re.I)
_INDIA = re.compile(r"\bindia\b|south asia", re.I)  # not "Indiana" or "Indianapolis"


def open_to_india(where: str | None) -> bool:
    return bool(_OPEN.search(where or ""))


def _wanted(title: str, terms: SearchTerms) -> bool:
    """A tech role, or one that names a role you search for."""
    t = title.lower()
    return bool(ROLE_WORDS.search(t)) or any(q.lower() in t for q in terms.queries)


def _remote(where: str | None) -> str:
    return f"Remote ({where.strip()})" if where and where.strip() and "remote" not in where.lower() else (where or "Remote")


# ------------------------------------------------------------------ RemoteOK
def fetch_remoteok(terms: SearchTerms) -> list[RawPosting]:
    out = []
    for j in get_json("https://remoteok.com/api", "Remote OK"):
        if not j.get("id") or not j.get("position"):
            continue  # the first item is the API's terms, not a job
        where = j.get("location") or ""
        if not open_to_india(where) or not _wanted(j["position"], terms):
            continue
        out.append(
            RawPosting(
                source="remoteok",
                external_id=str(j["id"]),
                url=j.get("url") or j.get("apply_url"),
                title=j["position"],
                company=j.get("company") or "",
                location=_remote(where or "Worldwide"),
                description=partial(_text, j.get("description")),
                posted_at=_epoch(j.get("epoch")),
                india_checked=bool(_INDIA.search(where)),
                pay=make_pay(j.get("salary_min") or None, j.get("salary_max") or None, "USD", "year",
                             note="Stated in the posting (Remote OK)"),
            )
        )
    return out


# ------------------------------------------------------------------ Jobicy
def fetch_jobicy(terms: SearchTerms) -> list[RawPosting]:
    out = []
    for j in get_json("https://jobicy.com/api/jobs", "Jobicy", params={"count": 100, "geo": "india"}).get("jobs") or []:
        title = j.get("jobTitle") or ""
        where = j.get("jobGeo") or ""
        if not title or not open_to_india(where) or not _wanted(title, terms):
            continue
        out.append(
            RawPosting(
                source="jobicy",
                external_id=str(j.get("id") or ""),
                url=j.get("url"),
                title=title,
                company=j.get("companyName") or "",
                location=_remote(where or "Worldwide"),
                description=partial(_text, j.get("jobDescription") or j.get("jobExcerpt")),
                posted_at=feed_date(j.get("pubDate")),
                india_checked=True,  # asked for jobs open to India
                pay=make_pay(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency"),
                             period_from(j.get("salaryPeriod")), note="Stated in the posting (Jobicy)"),
            )
        )
    return out


# ------------------------------------------------------------------ Arbeitnow
ARBEITNOW_PAGES = 3


def fetch_arbeitnow(terms: SearchTerms) -> list[RawPosting]:
    found: list[dict[str, Any]] = []
    for page in range(1, ARBEITNOW_PAGES + 1):
        data = get_json("https://www.arbeitnow.com/api/job-board-api", "Arbeitnow", params={"page": page})
        found += data.get("data") or []
        if not (data.get("links") or {}).get("next"):
            break
    out = []
    for j in found:
        where = j.get("location") or ""
        # Arbeitnow is a German board: most "remote" roles there are remote within Germany or the EU.
        if not j.get("remote") or not open_to_india(where) or not _wanted(j.get("title") or "", terms):
            continue
        out.append(
            RawPosting(
                source="arbeitnow",
                external_id=j.get("slug"),
                url=j.get("url"),
                title=j.get("title") or "",
                company=j.get("company_name") or "",
                location=_remote(where),
                description=partial(_text, j.get("description")),
                posted_at=_epoch(j.get("created_at")),
            )
        )
    return out


# ------------------------------------------------------------------ We Work Remotely
WWR_FEED = "https://weworkremotely.com/categories/remote-programming-jobs.rss"


def fetch_wwr(terms: SearchTerms) -> list[RawPosting]:
    out = []
    for it in get_xml(WWR_FEED, "We Work Remotely").findall("./channel/item"):
        company, _, title = xml_text(it, "title").partition(": ")  # "Acme: Senior Backend Engineer"
        if not title:
            company, title = "", company
        where = xml_text(it, "region")
        if not open_to_india(where) or not _wanted(title, terms):
            continue
        out.append(
            RawPosting(
                source="wwr",
                external_id=xml_text(it, "guid") or None,
                url=xml_text(it, "link") or None,
                title=title,
                company=company,
                location=_remote(where or "Anywhere in the World"),
                description=partial(_text, xml_text(it, "description")),
                posted_at=feed_date(xml_text(it, "pubDate")),
                india_checked=bool(_INDIA.search(where)),
            )
        )
    return out
