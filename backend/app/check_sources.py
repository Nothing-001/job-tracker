"""Check job sources live: which ones respond, how many openings they list, and how many are in India.

    python -m app.check_sources                      # every company in the built-in list
    python -m app.check_sources --company adobe nvidia
    python -m app.check_sources --source https://jobs.lever.co/cred razorpay
    python -m app.check_sources --boards             # Adzuna, Jooble, Himalayas, Hacker News
    python -m app.check_sources --json report.json   # also save the full results

Nothing is stored in the database. Use it after changing the company list, or when Discover's Sources tab
shows a source failing. Sites whose robots.txt asks automated tools to stay away are reported as "skip".
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from .config import get_settings
from .services import catalog
from .services import sources as S
from .services.fetching import PlannedSource, fetch_one, search_terms
from .textutil import console_safe
from .user_settings import Preferences


def main(argv: list[str] | None = None) -> int:
    console_safe()
    ap = argparse.ArgumentParser(description="Check job sources live.")
    ap.add_argument("--company", nargs="*", default=None, help="catalog ids (default: all companies with sources)")
    ap.add_argument("--source", nargs="*", default=None, help="careers links, platform:name tokens or company names")
    ap.add_argument("--boards", action="store_true", help="also check Adzuna, Jooble, Himalayas and Hacker News")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--json", help="write the full results to this file")
    args = ap.parse_args(argv)

    plan: list[PlannedSource] = []
    if args.source:
        for text in args.source:
            try:
                tok = S.parse_source(text)
            except ValueError as e:
                print(f"skip  {text}: {e}")
                continue
            comp = catalog.BY_TOKEN.get(tok)
            plan.append(PlannedSource(tok, comp.name if comp else tok, comp.id if comp else None, comp.name if comp else None))
    if args.company is not None or not args.source:
        ids = args.company or [c.id for c in catalog.CATALOG if c.sources]
        for cid in ids:
            comp = catalog.BY_ID.get(cid)
            if not comp:
                print(f"skip  {cid}: not in the built-in list")
                continue
            if not comp.sources:
                print(f"info  {comp.name}: no automatic source; careers page {catalog.portal_of(comp)}")
            plan += [PlannedSource(t, comp.name, comp.id, comp.name) for t in comp.sources]
    if args.boards:
        cfg = get_settings()
        if cfg.adzuna_app_id and cfg.adzuna_app_key:
            plan.append(PlannedSource("adzuna", "Adzuna"))
        else:
            print("skip  Adzuna: no ADZUNA_APP_ID / ADZUNA_APP_KEY in backend/.env")
        if cfg.jooble_api_key:
            plan.append(PlannedSource("jooble", "Jooble"))
        else:
            print("skip  Jooble: no JOOBLE_API_KEY in backend/.env")
        if cfg.jsearch_api_key:
            plan.append(PlannedSource("jsearch", "JSearch"))
        else:
            print("skip  JSearch: no JSEARCH_API_KEY in backend/.env")
        if cfg.serpapi_api_key:
            plan.append(PlannedSource("serpapi", "SerpApi"))
        else:
            print("skip  SerpApi: no SERPAPI_API_KEY in backend/.env")
        plan += [PlannedSource("himalayas", "Himalayas"), PlannedSource("hn", "Hacker News")]

    terms = search_terms(Preferences())
    print(f"Checking {len(plan)} sources (roles: {', '.join(terms.queries)}; India only: {terms.india})…\n")
    started = time.monotonic()
    rows = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for res, raws in pool.map(lambda p: fetch_one(p, terms, {}), plan):
            india = [r for r in raws if r.india_checked or S.is_indian(r.location)]
            sample = (india or raws)[0].title if raws else ""
            ok = "ok  " if res.ok else ("skip" if res.skipped else "FAIL")
            detail = f"{res.fetched:4d} listed, {len(india):4d} in India  {sample[:50]}" if res.ok else (res.error or "")
            resolved = f" -> {res.resolved}" if res.resolved else ""
            print(f"{ok}  {res.label[:28]:28s} {res.token[:44]:44s}{resolved}  {detail}  ({res.seconds}s)")
            rows.append({**res.__dict__, "in_india": len(india), "sample": [r.title for r in (india or raws)[:5]]})
    bad = [r for r in rows if not r["ok"] and not r["skipped"]]
    skipped = [r for r in rows if r["skipped"]]
    worked = len(rows) - len(bad) - len(skipped)
    print(f"\n{worked} of {len(rows)} sources worked in {time.monotonic() - started:.0f}s.")
    if skipped:
        print(f"Left alone on purpose ({len(skipped)}): the site's robots.txt says no, or the company has no public job feed.")
    if bad:
        print("Failed:")
        for r in bad:
            print(f"  {r['token']}: {r['error']}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(rows, f, indent=2, default=str)
        print(f"Saved {args.json}")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
