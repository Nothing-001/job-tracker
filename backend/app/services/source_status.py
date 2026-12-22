"""Discover → Sources: how each source you read did on the last check, and trying out a careers link before adding it."""

import httpx
from sqlalchemy.orm import Session

from ..config import get_settings
from ..errors import Invalid, NoAnswer, NotFound
from ..models import User
from ..user_settings import Preferences, get_user_settings, preferences_of
from . import catalog
from . import sources as S
from .fetching import DETECT_VERSION, plan_sources, search_terms
from .filters import DROP_REASONS
from .registry import BOARDS
from .source_labels import ALERT_PLATFORMS, alert_coverage
from .sources import DiscoveryError


def overview(db: Session, user: User) -> dict:
    prefs = preferences_of(db, user)
    report = get_user_settings(db, user).discovery_report or {}
    last = _LastCheck(report)
    return {
        "groups": [{"id": g, "name": n} for g, n in catalog.GROUPS],
        "companies": _companies(prefs, last),
        "custom": _your_sites(prefs, last),
        "boards": _boards(prefs, last),
        "feeds": [{"url": url, **last.numbers(f"rss:{url}"), "skipped": last.of(f"rss:{url}").get("skipped")}
                  for url in prefs.rss_feeds],
        "alerts": _alerts(db, user),
        "last_run": last_run(report),
        "planned": len(plan_sources(prefs)),
        "drop_reasons": DROP_REASONS,
    }


class _LastCheck:
    """What the last check's report says about one source."""

    def __init__(self, report: dict):
        self._by_token = {r.get("token"): r for r in report.get("sources") or []}
        self._boards_found = report.get("resolved") or {}

    def of(self, token: str) -> dict:
        return self._by_token.get(token) or {}

    def numbers(self, token: str) -> dict:
        r = self.of(token)
        return {k: r.get(k) for k in ("ok", "fetched", "kept", "error")}

    def _found(self, token: str) -> str | None:
        """The job board an auto: company turned out to use."""
        entry = self._boards_found.get(token) or {}
        return entry.get("to") if token.startswith("auto:") and entry.get("v") == DETECT_VERSION else None

    def careers_site(self, token: str, portal: str | None = None) -> dict:
        r, found = self.of(token), self._found(token)
        return {
            "token": token, "platform": S.platform_name(found or token), "board": S.board_label(found or token),
            "careers_url": S.careers_page(found or token) or portal,
            **self.numbers(token), "skipped": r.get("skipped"), "resolved": found, "note": r.get("note"),
            "dropped": r.get("dropped") or {}, "unreachable": bool(r.get("unreachable")),
        }


def _companies(prefs: Preferences, last: _LastCheck) -> list[dict]:
    selected = set(prefs.companies)
    out = []
    for c in catalog.CATALOG:
        portal = catalog.portal_of(c)
        out.append({
            "id": c.id, "name": c.name, "group": c.group, "hubs": list(c.hubs), "automatic": bool(c.sources),
            "portal": portal, "note": c.note, "default": c.default, "selected": c.id in selected, "new": catalog.is_new(c),
            "sources": [last.careers_site(t, portal) for t in c.sources],
        })
    return out


def _your_sites(prefs: Preferences, last: _LastCheck) -> list[dict]:
    out = []
    for t in prefs.career_sites:
        comp = catalog.BY_TOKEN.get(t)
        out.append({"label": comp.name if comp else t.split(":", 1)[-1], **last.careers_site(t)})
    return out


def _boards(prefs: Preferences, last: _LastCheck) -> list[dict]:
    s = get_settings()
    return [{
        "id": b.id, "name": b.label, "enabled": b.enabled(prefs), "configured": b.configured(s), "about": b.about,
        "key_from": b.key_from, "remote_only": b.remote_only, **last.numbers(b.id), "dropped": last.of(b.id).get("dropped") or {},
    } for b in BOARDS]


def _alerts(db: Session, user: User) -> list[dict]:
    coverage = alert_coverage(db, user.id)
    none_yet = {"emails": 0, "jobs": 0, "last_email": None}
    return [{"id": pid, "name": name, "setup_url": url, **none_yet, **coverage.get(pid, {})}
            for pid, name, _, url in ALERT_PLATFORMS]


def last_run(report: dict) -> dict | None:
    """The last check in numbers. Companies with no public job feed aren't counted as read or as failed."""
    if not report:
        return None
    runs = report.get("sources") or []
    failed = [r for r in runs if not r.get("ok")]
    return {
        **{k: report.get(k) for k in ("ran_at", "seconds", "fetched", "added", "ai_scored", "closing")},
        "read": sum(1 for r in runs if r.get("ok")),
        "no_feed": sum(1 for r in runs if r.get("skipped") == "no_feed"),
        "opted_out": sum(1 for r in runs if r.get("skipped") == "robots"),
        "failed": sum(1 for r in failed if not r.get("skipped")),
        "bot_checks": sum(1 for r in failed if "answered with a bot check" in (r.get("error") or "")),
    }


def try_source(text: str, prefs: Preferences) -> dict:
    """A careers link or company name, read right away: which platform it is and what it lists today."""
    try:
        token = S.parse_source(text)
    except ValueError as e:
        raise Invalid(str(e)) from e
    try:
        found = S.detect(token.split(":", 1)[1]) if token.startswith("auto:") else token
        if not found:
            raise NotFound("Couldn't find that company on Greenhouse, Lever, Ashby, Workable or SmartRecruiters. Paste a "
                           "link to one of its job postings instead.")
        comp = catalog.BY_TOKEN.get(found)
        raws = S.fetch_token(found, comp.name if comp else None, search_terms(prefs))
    except DiscoveryError as e:  # includes "the site's robots.txt says no"
        raise Invalid(str(e)) from e
    except httpx.HTTPError:
        raise NoAnswer("Couldn't reach that careers site right now.") from None
    except (ValueError, KeyError, TypeError, AttributeError):
        raise NoAnswer("That careers site answered with data in an unexpected format.") from None
    india = [r for r in raws if S.is_indian(r.location) or r.india_checked]
    return {
        "token": token,
        "resolved": found if found != token else None,
        "platform": S.platform_name(found),
        "company": raws[0].company if raws else None,
        "careers_url": S.careers_page(found),
        "fetched": len(raws),
        "in_india": len(india),
        "sample": [{"title": r.title, "location": r.location} for r in (india or raws)[:5]],
    }
