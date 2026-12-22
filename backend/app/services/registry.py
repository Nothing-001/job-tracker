"""The source registry: every place jobs could come from, how the app reads it (or why it doesn't), and how each one
is doing. Nothing is left out silently: a source the app can't or won't read is listed with the reason.

Two tables live here:

- BOARDS: the search APIs and feeds a check reads (not company boards, which come from the catalog and your own
  careers links). Each has a `use_<id>` switch in your settings; some need a key in backend/.env.
- REGISTRY: one entry per source, readable or not, for the registry view (GET /api/jobs/sources/registry).

`record_checks` keeps per-source counts after each check (models.SourceStat): last success, last error, and the
error rate over the most recent checks.
"""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..clock import utcnow
from ..config import Settings
from ..models import JobPosting, SourceStat, User
from ..user_settings import Preferences
from . import sources as S
from .sources import RawPosting, SearchTerms


# ------------------------------------------------------------------ search APIs and feeds a check reads
@dataclass(frozen=True)
class Board:
    id: str  # the source token, and the `use_<id>` switch in Preferences
    name: str
    fetch: Callable[[SearchTerms], list[RawPosting]]
    setup: str  # shown in Settings: how to turn it on, or what it covers
    keys: tuple[str, ...] = ()  # Settings fields that must be set for it to work
    remote_only: bool = False  # only read when you allow remote roles
    credit: str | None = None  # link shown next to its jobs, where its terms ask for one

    def configured(self, s: Settings) -> bool:
        return all(getattr(s, k, None) for k in self.keys)

    def enabled(self, prefs: Preferences) -> bool:
        return bool(getattr(prefs, f"use_{self.id}", False))

    def planned(self, prefs: Preferences, s: Settings) -> bool:
        return self.enabled(prefs) and self.configured(s) and (prefs.remote_ok or not self.remote_only)


BOARDS: tuple[Board, ...] = (
    Board("adzuna", "Adzuna", S.fetch_adzuna,
          "Free key from developer.adzuna.com → ADZUNA_APP_ID and ADZUNA_APP_KEY in backend/.env",
          keys=("adzuna_app_id", "adzuna_app_key")),
    Board("jooble", "Jooble", S.fetch_jooble,
          "Free India key from in.jooble.org/api/about → JOOBLE_API_KEY in backend/.env", keys=("jooble_api_key",)),
    Board("jsearch", "JSearch (Google for Jobs)", S.fetch_jsearch,
          "Key from openwebninja.com/api/jsearch → JSEARCH_API_KEY in backend/.env. The free plan is 200 searches a "
          "month: checks use one each (up to 130 a month) and Check on Google the rest.", keys=("jsearch_api_key",)),
    Board("serpapi", "SerpApi (Google Jobs)", S.fetch_serpapi,
          "Free key from serpapi.com → SERPAPI_API_KEY in backend/.env. The free plan is 250 searches a month: checks "
          "use one each, up to 4 a day and 240 a month.", keys=("serpapi_api_key",)),
    Board("apify", "Apify: company careers sites", S.fetch_apify,
          "Paid per job ($0.012 a job on Apify's free plan). Token from console.apify.com → APIFY_TOKEN in "
          "backend/.env. Reads jobs in India from companies' own hiring systems, once a day, up to "
          "APIFY_MONTHLY_JOBS (350) a month, about $4.50, inside Apify's $5 free monthly credit.",
          keys=("apify_token",)),
    Board("himalayas", "Himalayas (remote jobs)", S.fetch_himalayas, "Only used when remote roles are allowed.",
          remote_only=True, credit="https://himalayas.app"),
    Board("remoteok", "Remote OK (remote jobs)", S.fetch_remoteok,
          "Remote jobs open to people in Asia or anywhere. Only used when remote roles are allowed.",
          remote_only=True, credit="https://remoteok.com"),
    Board("jobicy", "Jobicy (remote jobs)", S.fetch_jobicy,
          "Remote jobs open to people in India. Only used when remote roles are allowed.",
          remote_only=True, credit="https://jobicy.com"),
    Board("wwr", "We Work Remotely", S.fetch_wwr,
          "Its programming feed, jobs open anywhere. Only used when remote roles are allowed.",
          remote_only=True, credit="https://weworkremotely.com"),
    Board("arbeitnow", "Arbeitnow (remote jobs)", S.fetch_arbeitnow,
          "Its remote jobs (most of its other jobs are in Germany). Only used when remote roles are allowed.",
          remote_only=True, credit="https://www.arbeitnow.com"),
    Board("hn", "Hacker News: Who is hiring?", S.fetch_hn, "The monthly thread, filtered to India and remote-friendly posts.",
          credit="https://news.ycombinator.com/submitted?id=whoishiring"),
)
BOARDS_BY_ID = {b.id: b for b in BOARDS}


# ------------------------------------------------------------------ every source, readable or not
@dataclass(frozen=True)
class Entry:
    id: str
    name: str
    group: str  # a key of GROUPS
    method: str  # how the app reads it, or "Not read" with the reason in `reason`
    cost: str
    restrictions: str  # the site's own rules the app keeps to
    kinds: tuple[str, ...] = ()  # source-token kinds whose jobs and checks count for this entry
    alert: str | None = None  # alert-email platform id (source_labels.ALERT_PLATFORMS) whose jobs count here
    reason: str = ""  # why it isn't read directly (empty when it is)
    url: str | None = None


GROUPS = {
    "boards": "Job boards",
    "search": "Search APIs",
    "remote": "Remote-job feeds",
    "ats": "Hiring platforms (company boards)",
    "other": "Other ways in",
}

_ALERTS_ONLY = "Read through its job-alert emails (Gmail), which the app reads like any other email."
_TERMS = "Its terms forbid automated collection, so the app doesn't read the site. "
_FREE = "Free"

REGISTRY: tuple[Entry, ...] = (
    # Job boards: none can be read directly. Each is covered by its alert emails, and many of their jobs also reach
    # the app from the company's own board, JSearch (Google for Jobs) or the twin lookup.
    Entry("linkedin", "LinkedIn", "boards", "Job-alert emails", _FREE, "No scraping or automation (User Agreement 8.2).",
          kinds=(), alert="linkedin", url="https://www.linkedin.com/jobs/",
          reason=_TERMS + "Its job API is only for posting jobs, by approved partners. " + _ALERTS_ONLY +
          " Jobs from LinkedIn alerts are matched to the company's own careers site where possible."),
    Entry("naukri", "Naukri", "boards", "Job-alert emails", _FREE, "No robots or crawling (Info Edge terms).",
          alert="naukri", url="https://www.naukri.com/", reason=_TERMS + "No public API. " + _ALERTS_ONLY),
    Entry("indeed", "Indeed", "boards", "Job-alert emails", _FREE, "No scraping; its Publisher API closed to new users.",
          alert="indeed", url="https://in.indeed.com/", reason=_TERMS + "No open API. " + _ALERTS_ONLY),
    Entry("glassdoor", "Glassdoor", "boards", "Job-alert emails", _FREE, "No scraping; its API is closed.",
          alert="glassdoor", url="https://www.glassdoor.co.in/Job/index.htm", reason=_TERMS + "No open API. " + _ALERTS_ONLY),
    Entry("instahyre", "Instahyre", "boards", "Job-alert emails", _FREE, "Its terms page refuses automated readers (403).",
          alert="instahyre", url="https://www.instahyre.com/",
          reason="Jobs are shown to signed-in candidates, and its terms couldn't be confirmed to allow reading. " + _ALERTS_ONLY),
    Entry("cutshort", "Cutshort", "boards", "Job-alert emails", _FREE,
          "Terms §7: no systematic or automated data collection. Its API is for approved customers.",
          alert="cutshort", url="https://cutshort.io/jobs", reason=_TERMS + _ALERTS_ONLY),
    Entry("hirist", "hirist", "boards", "Job-alert emails", _FREE, "Info Edge terms: no robots or crawling.",
          alert="hirist", url="https://www.hirist.tech/", reason=_TERMS + _ALERTS_ONLY),
    Entry("iimjobs", "iimjobs", "boards", "Job-alert emails", _FREE, "Info Edge terms: no robots or crawling.",
          alert="iimjobs", url="https://www.iimjobs.com/", reason=_TERMS + _ALERTS_ONLY),
    Entry("wellfound", "Wellfound (AngelList Talent)", "boards", "Job-alert emails", _FREE,
          "Terms §III: no automated harvesting.", alert="wellfound", url="https://wellfound.com/jobs",
          reason=_TERMS + _ALERTS_ONLY + " Many of its startups also post on Greenhouse, Lever or Ashby, which the app reads."),
    Entry("yc", "Y Combinator: Work at a Startup", "boards", "Company boards (YC startups group)", _FREE,
          "Its terms forbid scraping; it has no public jobs API.", url="https://www.workatastartup.com/jobs",
          reason="The site isn't read. Instead, YC startups hiring in India are in the catalog (the \"Y Combinator "
          "startups\" group) and read from their own Greenhouse, Lever, Ashby or other boards."),
    Entry("foundit", "foundit (Monster India)", "boards", "Job-alert emails", _FREE, "Refuses automated readers (403).",
          alert="foundit", url="https://www.foundit.in/", reason="Its site refuses the app (HTTP 403). " + _ALERTS_ONLY),
    Entry("internshala", "Internshala", "boards", "Job-alert emails", _FREE, "No public API.", alert="internshala",
          url="https://internshala.com/", reason="No public API, and its terms couldn't be read. " + _ALERTS_ONLY),
    Entry("unstop", "Unstop", "boards", "Job-alert emails", _FREE, "No public API.", alert="unstop",
          url="https://unstop.com/jobs", reason="No public API, and its terms couldn't be read. " + _ALERTS_ONLY),
    Entry("peerlist", "Peerlist", "boards", "Job-alert emails", _FREE, "Its terms page refuses automated readers (403).",
          alert="peerlist", url="https://peerlist.io/jobs", reason="No public API, and its terms couldn't be read. " + _ALERTS_ONLY),
    *(Entry(pid, name, "boards", "Job-alert emails", _FREE, "No public API.", alert=pid, url=url,
            reason="No public API. " + _ALERTS_ONLY)
      for pid, name, url in (("apna", "apna", "https://apna.co/"), ("shine", "Shine", "https://www.shine.com/"),
                             ("timesjobs", "TimesJobs", "https://www.timesjobs.com/"))),
    Entry("remotive", "Remotive", "remote", "Not read", _FREE, "robots.txt disallows its API for automated tools.",
          url="https://remotive.com/", reason="Its robots.txt asks automated tools not to read its API, so the app doesn't."),
    Entry("themuse", "The Muse", "search", "Not read", _FREE, "", url="https://www.themuse.com/",
          reason="Its public jobs API no longer answers (HTTP 404 in December 2026)."),
    Entry("telegram", "Telegram job channels", "other", "Not read", _FREE,
          "Terms for Content Licensing: no access to content except as an ordinary user, a Telegram client or a bot.",
          url="https://telegram.org/tos/content-licensing",
          reason="Telegram's terms allow reading channel content only as an ordinary user, or through a Telegram client "
          "or bot that follows its API terms. The public preview pages (t.me/s/...) are for people, so the app doesn't "
          "read them. Open the channel in Telegram yourself and use Import a job in Discover for the ones you like (paste the link or the text)."),
    Entry("whatsapp", "WhatsApp groups and channels", "other", "Not read", _FREE,
          "Terms of Service: no access to the service by automated means.",
          url="https://www.whatsapp.com/legal/terms-of-service",
          reason="WhatsApp has no way to read groups or channels: its terms forbid automated access, and its business "
          "API only sends messages. Groups are private. Open the group yourself and use Import a job in Discover for the ones you like (paste the link or the text)."),
    # Search APIs and feeds the app reads (BOARDS)
    Entry("adzuna", "Adzuna", "search", "Official API (your key)", "Free key", "Attribution to Adzuna.", kinds=("adzuna",)),
    Entry("jooble", "Jooble", "search", "Official API (your key)", "Free key, daily limit", "Keys are per country.",
          kinds=("jooble",)),
    Entry("jsearch", "JSearch: Google for Jobs (LinkedIn, Indeed, Glassdoor and company listings)", "search",
          "Licensed API (your key)", "Free: 200 searches a month", "The app stops at 190 a month.", kinds=("jsearch",)),
    Entry("serpapi", "SerpApi: Google Jobs (company careers pages, including ones that refuse the app)", "search",
          "Licensed API (your key)", "Free: 250 searches a month", "The app stops at 240 a month and 4 a day.",
          kinds=("serpapi",), url="https://serpapi.com/google-jobs-api"),
    Entry("theirstack", "TheirStack job search API", "search", "Not read", "Free: 200 job credits a month",
          "One credit per job returned.", url="https://theirstack.com/",
          reason="Its free plan returns at most 200 jobs a month, too few to search with."),
    Entry("jobspipe", "JobsPipe", "search", "Not read", "Free: 100 requests a month, card on file", "",
          url="https://jobspipe.dev/pricing", reason="Its free plan needs a card on file; not used while free keys without one exist."),
    Entry("careerjet", "Careerjet", "search", "Not read", "Free affiliate key",
          "Built for showing results on a website: it asks for the viewer's IP address and sends you through its tracking links.",
          url="https://www.careerjet.com/partners/api/",
          reason="Not used (read on 21 Dec). Its terms are for partners who show job search on their websites for a "
                 "revenue share; they ban building an independent job database or search index from its data, and "
                 "they need a declared fixed IP address, which a laptop at home doesn't have. India isn't confirmed "
                 "on its pages, and every request needs the viewer's IP, browser string and Referer."),
    Entry("apify", "Apify: Career Site Job Listing API", "search", "Paid data API (your token)",
          "$0.012 a job and $0.01 a run on the free plan; capped at 350 jobs a month (about $4.50)",
          "Pay per job; one run a day.", kinds=("apify",),
          url="https://apify.com/fantastic-jobs/career-site-job-listing-api"),
    Entry("apify_scrapers", "Apify scrapers for LinkedIn, Indeed, Glassdoor", "search", "Not read",
          "$0.04 to $5 per 1,000 jobs", "They scrape sites whose terms forbid it, through rotating proxies.",
          url="https://apify.com/store",
          reason="They read LinkedIn, Indeed and Glassdoor through rotating proxies, which those sites' terms forbid. "
          "No Apify actor was found for Naukri, Wellfound, Instahyre, Cutshort or YC."),
    Entry("himalayas", "Himalayas", "remote", "Public API", _FREE, "Credit and link back.", kinds=("himalayas",)),
    Entry("remoteok", "Remote OK", "remote", "Public JSON feed", _FREE, "Credit Remote OK and link to its listing.",
          kinds=("remoteok",)),
    Entry("jobicy", "Jobicy", "remote", "Public API", _FREE, "Credit Jobicy and link to its listing.", kinds=("jobicy",)),
    Entry("wwr", "We Work Remotely", "remote", "RSS feed", _FREE, "Link to its listing.", kinds=("wwr",)),
    Entry("arbeitnow", "Arbeitnow", "remote", "Public API", _FREE, "Link back to Arbeitnow.", kinds=("arbeitnow",)),
    Entry("hn", "Hacker News: Who is hiring?", "other", "Official API (Algolia)", _FREE, "", kinds=("hn",)),
    Entry("rss", "Your RSS and Atom feeds", "other", "RSS / Atom", _FREE, "", kinds=("rss",)),
    # Hiring platforms: read from each company's public job board
    *(Entry(k, p.name if p.name != "Careers site" else f"Careers site ({k})", "ats",
            "Public job-board API" if p.listing == "full" else "Public job search on the company's site",
            _FREE, "robots.txt, pacing, and a pause after any bot check.", kinds=(k,))
      for k, p in S.PLATFORMS.items()),
    Entry("successfactors", "SAP SuccessFactors", "ats", "Not read", _FREE, "",
          reason="No public jobs feed: its RSS link answers 404 on the sites tried (SAP, Siemens, Nutanix). SAP's and "
          "Nutanix's terms of use also forbid bots and scrapers. Those companies are in the \"No public feed\" group, "
          "covered by alerts and Google."),
    Entry("icims_taleo_jobvite", "iCIMS, Taleo, Jobvite", "ats", "Not read", _FREE, "",
          reason="No public jobs API: only web pages, which differ by company. Their companies are covered by alerts "
          "and Google."),
    Entry("darwinbox_keka", "Darwinbox, Keka", "ats", "Not read", _FREE, "",
          reason="Indian hiring systems with no documented public jobs feed. Their companies are covered by alerts "
          "and Google."),
    Entry("alerts_other", "Company careers-site alerts (Google, Microsoft, Workday...)", "other", "Job-alert emails",
          _FREE, "", alert="*company*",
          reason="Companies whose own sites can't be read send alert emails, which the app reads."),
)


# ------------------------------------------------------------------ keeping count
def record_checks(db: Session, user: User, results: list, resolved: dict | None = None) -> None:
    """After a check: add each source's outcome to its counts. Companies with no feed aren't counted (nothing to
    read). An auto-detected company counts under the board it was found on."""
    resolved = resolved or {}
    now = utcnow()
    rows = {r.source: r for r in db.scalars(select(SourceStat).where(SourceStat.user_id == user.id))}
    for res in results:
        if res.skipped == "no_feed":
            continue
        token = ((resolved.get(res.token) or {}).get("to") if res.token.startswith("auto:") else None) or res.token
        st = rows.get(token[:400])
        if st is None:
            st = SourceStat(user_id=user.id, source=token[:400], checks=0, failures=0, recent=[], last_fetched=0, last_kept=0)
            db.add(st)
            rows[st.source] = st
        st.checks += 1
        st.recent = [*(st.recent or []), 1 if res.ok else 0][-SourceStat.RECENT:]
        if res.ok:
            st.last_ok_at, st.last_fetched, st.last_kept = now, res.fetched, res.kept
        else:
            st.failures += 1
            st.last_error, st.last_error_at = (res.error or "failed")[:500], now
    db.flush()


# ------------------------------------------------------------------ the registry view
def _kind(source: str) -> str:
    return source.split(":", 1)[0]


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt else None


def registry(db: Session, user: User, prefs: Preferences, s: Settings, planned: list[str]) -> dict:
    """Every registry entry with its status and numbers. `planned` are the tokens your settings select now."""
    stats: dict[str, list[SourceStat]] = defaultdict(list)
    for st in db.scalars(select(SourceStat).where(SourceStat.user_id == user.id)):
        stats[_kind(st.source)].append(st)
    jobs: dict[str, int] = defaultdict(int)
    alert_jobs: dict[str, int] = defaultdict(int)
    for source, n in db.execute(
        select(JobPosting.source, func.count()).where(JobPosting.user_id == user.id).group_by(JobPosting.source)
    ):
        kind, _, key = source.partition(":")
        jobs[kind] += n
        if kind == "alert":
            alert_jobs[key] += n
    also: dict[str, int] = defaultdict(int)
    for (on,) in db.execute(select(JobPosting.also_on).where(JobPosting.user_id == user.id, JobPosting.also_on.is_not(None))):
        for src in set(map(_kind, on or [])):
            also[src] += 1
    planned_kinds: dict[str, int] = defaultdict(int)
    for t in planned:
        planned_kinds[_kind(t)] += 1
    alert_ids = {e.alert for e in REGISTRY if e.alert}

    out = []
    for e in REGISTRY:
        rows = [st for k in e.kinds for st in stats.get(k, [])]
        recent = [x for st in rows for x in (st.recent or [])]
        last_ok = max((st.last_ok_at for st in rows if st.last_ok_at), default=None)
        failing = [st for st in rows if st.recent and st.recent[-1] == 0]
        found = sum(jobs.get(k, 0) for k in e.kinds)
        if e.alert == "*company*":
            found += sum(n for k, n in alert_jobs.items() if k not in alert_ids)
        elif e.alert:
            found += alert_jobs.get(e.alert, 0)
        status, detail = _status(e, prefs, s, planned_kinds, rows, failing)
        out.append({
            "id": e.id, "name": e.name, "group": e.group, "method": e.method, "cost": e.cost,
            "restrictions": e.restrictions, "reason": e.reason, "url": e.url,
            "status": status, "detail": detail,
            "sources": sum(planned_kinds.get(k, 0) for k in e.kinds),
            "jobs": found, "also_listed": sum(also.get(k, 0) for k in e.kinds),
            "last_ok_at": _iso(last_ok),
            "last_error": max(rows, key=lambda st: st.last_error_at or datetime.min).last_error if failing else None,
            "error_rate": round(recent.count(0) / len(recent), 2) if recent else None,
            "checks": sum(st.checks for st in rows),
        })
    return {"groups": GROUPS, "entries": out}


STATUSES = {
    "working": "Working",
    "partial": "Partly working",
    "failing": "Failing",
    "blocked": "Blocked by the site",
    "waiting": "Not checked yet",
    "off": "Turned off",
    "needs_key": "Needs a key",
    "remote_off": "Needs remote roles allowed",
    "alerts": "Alert emails only",
    "unsupported": "Not read",
}


def _status(e: Entry, prefs: Preferences, s: Settings, planned: dict[str, int], rows: list[SourceStat],
            failing: list[SourceStat]) -> tuple[str, str]:
    board = BOARDS_BY_ID.get(e.id)
    if not e.kinds:
        return ("alerts", e.reason) if e.alert else ("unsupported", e.reason)
    if board and not board.configured(s):
        return "needs_key", board.setup
    if board and not board.enabled(prefs):
        return "off", "Turned off in Settings → Job search."
    if board and board.remote_only and not prefs.remote_ok:
        return "remote_off", "Allow remote roles in Settings → Job search to read it."
    if not any(planned.get(k) for k in e.kinds):
        return "off", "None of your selected companies or careers links use it."
    if not rows:
        return "waiting", "It's read on the next check."
    if not failing:
        return "working", ""
    blocked = [st for st in failing if "bot check" in (st.last_error or "") or "robots.txt" in (st.last_error or "")]
    if blocked and len(blocked) == len(failing):
        return "blocked", f"{len(blocked)} of {len(rows)} answered with a bot check or opted out; the app leaves them alone."
    if len(failing) == len(rows):
        return "failing", failing[0].last_error or ""
    return "partial", f"{len(failing)} of {len(rows)} failed on the last check."
