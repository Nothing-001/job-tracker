"""Check job sources live: which ones respond, how many openings they list, and how many are in India.

    python -m app.check_sources                      # every company in the built-in list
    python -m app.check_sources --company adobe nvidia
    python -m app.check_sources --source https://jobs.lever.co/cred razorpay
    python -m app.check_sources --boards             # also the search APIs and feeds (one search of each plan)
    python -m app.check_sources --json report.json   # also save the full results

Nothing is stored in the database. Use it after changing the company list, or when Discover's Sources tab
shows a source failing. Sites whose robots.txt asks automated tools to stay away are reported as "skip". A site the
app is leaving alone after a bot check or a rate limit isn't asked here either, and the app keeps to the waits that
start here (sources/polite.py). The pace of requests isn't shared, so don't run it while the app is checking.
"""

import argparse
import json
import sys
import time

from .config import get_settings
from .services import catalog
from .services import sources as S
from .services.fetching import PlannedSource, fetch_one, search_terms
from .services.registry import BOARDS
from .textutil import console_safe
from .user_settings import Preferences


def main(argv: list[str] | None = None) -> int:
    console_safe()
    ap = argparse.ArgumentParser(description="Check job sources live.")
    ap.add_argument("--company", nargs="*", default=None, help="catalog ids (default: all companies with sources)")
    ap.add_argument("--source", nargs="*", default=None, help="careers links, platform:name tokens or company names")
    ap.add_argument("--boards", action="store_true", help="also check the search APIs and feeds; ones with a monthly plan use one search")
    ap.add_argument("--workers", type=int, default=get_settings().discovery_workers)
    ap.add_argument("--json", help="write the full results to this file")
    args = ap.parse_args(argv)

    plan = _pasted(args.source or [])
    if args.company is not None or not args.source:
        plan += _companies(args.company or [c.id for c in catalog.CATALOG if c.sources])
    if args.boards:
        plan += _boards()
    started = time.monotonic()
    rows = _read(plan, args.workers)
    bad = _sum_up(rows, time.monotonic() - started)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, default=str)
        print(f"Saved {args.json}")
    return 1 if bad else 0


# ------------------------------------------------------------------ what to read
def _pasted(sources: list[str]) -> list[PlannedSource]:
    plan = []
    for text in sources:
        try:
            tok = S.parse_source(text)
        except ValueError as e:
            print(f"skip  {text}: {e}")
            continue
        comp = catalog.BY_TOKEN.get(tok)
        plan.append(PlannedSource(tok, comp.name if comp else tok, comp.id if comp else None, comp.name if comp else None))
    return plan


def _companies(ids: list[str]) -> list[PlannedSource]:
    plan: list[PlannedSource] = []
    for cid in ids:
        comp = catalog.BY_ID.get(cid)
        if not comp:
            print(f"skip  {cid}: not in the built-in list")
            continue
        if not comp.sources:
            print(f"info  {comp.name}: no automatic source; careers page {catalog.portal_of(comp)}")
        plan += [PlannedSource(t, comp.name, comp.id, comp.name) for t in comp.sources]
    return plan


def _boards() -> list[PlannedSource]:
    plan = []
    for b in BOARDS:
        if not b.configured(get_settings()):
            print(f"skip  {b.name}: no key. {b.key_from}")
        elif b.paid:
            print(f"skip  {b.name}: every job it returns costs money, so only a check reads it")
        else:
            plan.append(PlannedSource(b.id, b.name))
    return plan


# ------------------------------------------------------------------ reading it, and what came of it
def _read(plan: list[PlannedSource], workers: int) -> list[dict]:
    terms = search_terms(Preferences())
    print(f"Checking {len(plan)} sources (roles: {', '.join(terms.queries)}; India only: {terms.india})…\n")

    def read(src: PlannedSource) -> dict:
        res, raws = fetch_one(src, terms, {})
        india = [r for r in raws if r.india_checked or S.is_indian(r.location)]
        sample = (india or raws)[0].title if raws else ""
        ok = "ok  " if res.ok else ("skip" if res.skipped else "FAIL")
        detail = f"{res.fetched:4d} listed, {len(india):4d} in India  {sample[:50]}" if res.ok else (res.error or "")
        resolved = f" -> {res.resolved}" if res.resolved else ""
        print(f"{ok}  {res.label[:28]:28s} {res.token[:44]:44s}{resolved}  {detail}  ({res.seconds}s)")
        return {**res.__dict__, "in_india": len(india), "sample": [r.title for r in (india or raws)[:5]]}

    return S.in_lanes(plan, lambda src: src.token, read, workers)


def _sum_up(rows: list[dict], seconds: float) -> list[dict]:
    """Prints how it went; returns the sources that failed."""
    bad = [r for r in rows if not r["ok"] and not r["skipped"]]
    skipped = [r for r in rows if r["skipped"]]
    print(f"\n{len(rows) - len(bad) - len(skipped)} of {len(rows)} sources worked in {seconds:.0f}s.")
    if skipped:
        print(f"Left alone on purpose ({len(skipped)}): the site's robots.txt says no, or the company has no public job feed.")
    if bad:
        print("Failed:")
        for r in bad:
            print(f"  {r['token']}: {r['error']}")
    return bad


if __name__ == "__main__":
    sys.exit(main())
