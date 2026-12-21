"""Walk through the sites that can only reach you by job-alert email: open each one's page in your own browser, say
what to switch on there, and wait for you.

Nothing here logs in, clicks or reads a page for you. It opens an address in your browser (like typing it) and prints
the steps; you do them. It's for the sites the app may not read (LinkedIn, Naukri, Indeed and the other job boards,
and the careers sites that have no public feed), whose alert emails the Gmail sync reads instead.

"Set up job alerts.cmd" runs it. From backend, with the venv:

    .venv\\Scripts\\python -m app.alert_setup          the sites you haven't marked done yet
    .venv\\Scripts\\python -m app.alert_setup --all    every site again

At each site: Enter opens it, then d = done (not asked again), s = skip for now, q = stop. Progress is kept in
data/alert-setup.json.

Until every site is done, the app also sends one reminder a day to your phone (see reminder_message and
scheduler._alert_setup_reminder). A job board counts as done once an alert email from it has arrived, whatever you marked.
"""

from __future__ import annotations

import json
import sys
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from sqlalchemy.orm import Session

from .config import get_settings
from .services import catalog
from .services.reminders import LATEST_HOUR
from .services.source_labels import ALERT_PLATFORMS, alert_coverage
from .user_settings import Preferences

# Job boards, in the order worth doing them. The rest of ALERT_PLATFORMS follow if they have a page to open.
BOARD_ORDER = ("linkedin", "naukri", "indeed", "glassdoor", "wellfound", "cutshort", "instahyre", "foundit", "hirist",
               "iimjobs", "internshala", "unstop", "peerlist", "apna", "shine", "timesjobs", "amazon")

FINISH = (
    "Set it to Daily and to email, and use the Gmail address you connected under Settings → Connections: the app "
    "can only read alerts that arrive in that inbox. Buttons are named differently from site to site: look for "
    "\"alert\", \"notify me\", \"email me\" or a bell."
)
SEARCH = "Search each of your roles (Settings → Job search) with the location India, or your cities."

# What to do on each job board. Where a site's wording is known it's named; the rest is what to look for.
BOARD_STEPS: dict[str, list[str]] = {
    "linkedin": [
        "Sign in. Search a role with the location India (or your cities).",
        "Above the results, switch on \"Set alert\". Choose Daily and Email.",
        "Repeat for each role. Your alerts are listed under Jobs → Job alerts.",
    ],
    "naukri": [
        "Sign in. Search a role and a location.",
        "Press \"Create job alert\" at the top of the results. Choose Daily.",
        "Repeat for each role, or one alert with several roles.",
    ],
    "indeed": [
        "Search a role with the location India. Sign in with your Gmail address if it asks.",
        "Switch on \"Get new jobs for this search by email\" and confirm your address.",
        "Repeat for each role. Manage them under Account → Job alerts.",
    ],
    "glassdoor": [
        "Sign in. Search a role with the location India.",
        "Switch on the job alert for the search (\"Create job alert\", often a bell near the results). Choose Daily.",
    ],
    "internshala": [
        "Sign in. Open your job preferences and fill in your roles and locations.",
        "Turn on email alerts for matching jobs and internships.",
    ],
}
GENERIC_BOARD = [
    "Sign in or create an account with your Gmail address.",
    SEARCH,
    "Save the search as an alert (the button may say \"Create alert\", \"Save search\" or \"Notify me\").",
]

WORKDAY = [
    "Workday keeps a separate account for each company: create one if it asks, with your Gmail address.",
    "Search the careers page with the location India (and a role). Look for \"Create job alert\" or a bell near the results.",
]
COMPANY = [
    "Open the careers search and filter by India (and a role if it has one).",
    "Look for \"Job alerts\", \"Create alert\", \"Get notified\" or \"Join our talent network\". Some sites need a sign-in.",
]
NO_PAGE = ["The app has no careers link for this one: a Google search for its careers page opens. Find its job search there."]


@dataclass(frozen=True)
class Site:
    id: str
    name: str
    kind: str  # "board" or "company"
    url: str
    steps: tuple[str, ...]


def _search_url(name: str) -> str:
    return "https://www.google.com/search?q=" + quote_plus(f"{name} careers India jobs")


def sites() -> list[Site]:
    """Every site that needs an alert: the job boards that have a page, then the companies the app can't read."""
    out: list[Site] = []
    boards = {pid: (name, url) for pid, name, _, url in ALERT_PLATFORMS if url}
    for pid in [*BOARD_ORDER, *[p for p in boards if p not in BOARD_ORDER]]:
        if pid not in boards:
            continue
        name, url = boards[pid]
        steps = BOARD_STEPS.get(pid) or GENERIC_BOARD
        out.append(Site(f"board:{pid}", name, "board", url, (*steps, FINISH)))
    seen = {urlparse(s.url).netloc for s in out}
    for c in catalog.CATALOG:
        if c.sources:
            continue  # read automatically
        steps = COMPANY
        if not c.portal:
            url, steps = _search_url(c.name), NO_PAGE + COMPANY
        elif urlparse(c.portal).netloc in seen:
            continue
        else:
            url = c.portal
            if "myworkdayjobs.com" in url:
                steps = WORKDAY
        out.append(Site(f"company:{c.id}", c.name, "company", url, (*steps, FINISH)))
        seen.add(urlparse(url).netloc)
    return out


def progress_file() -> Path:
    return get_settings().data_path / "alert-setup.json"


def _read() -> dict:
    try:
        data = json.loads(progress_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(state: dict) -> None:
    path = progress_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=1), encoding="utf-8")


def load_done() -> set[str]:
    done = _read().get("done", [])
    return {x for x in done if isinstance(x, str)} if isinstance(done, list) else set()


def save_done(done: set[str]) -> None:
    _write({**_read(), "done": sorted(done)})


# ------------------------------------------------------------------ the daily reminder on your phone
def remaining(db: Session, user_id: int) -> list[Site]:
    """Sites still to set up: not marked done, and (for a job board) no alert email from it has arrived yet."""
    done = load_done()
    heard = {f"board:{pid}" for pid, row in alert_coverage(db, user_id).items() if row["emails"] or row["jobs"]}
    return [s for s in sites() if s.id not in done and s.id not in heard]


def reminder_message(todo: list[Site]) -> dict | None:
    """The phone notification for these sites, or None when nothing is left."""
    if not todo:
        return None
    n = len(todo)
    names = ", ".join(s.name for s in todo[:3]) + (f" and {n - 3} more" if n > 3 else "")
    return {"title": f"Job alerts: {n} site{'s' if n > 1 else ''} still to set up",
            "body": f"Next: {names}. On the laptop, double-click Set up job alerts.cmd.",
            "url": "/discover", "tag": "alert-setup"}


def reminder_due(prefs: Preferences, now_local: datetime) -> bool:
    """Once a day, in the same hours as the morning summary (a day the laptop was off is skipped)."""
    reminded = _read().get("reminded_on")
    return (prefs.notify_alert_setup and prefs.digest_hour <= now_local.hour < max(LATEST_HOUR, prefs.digest_hour + 1)
            and reminded != now_local.date().isoformat())


def mark_reminded(day: date) -> None:
    _write({**_read(), "reminded_on": day.isoformat()})


def run(
    redo: bool = False,
    ask: Callable[[str], str] = input,
    show: Callable[[str], None] = print,
    open_page: Callable[[str], object] = webbrowser.open,
) -> int:
    """Go through the sites one by one. Returns how many were marked done in this run."""
    done = set() if redo else load_done()
    todo = [s for s in sites() if s.id not in done]
    if not todo:
        show("Every site is marked done. Run it again with --all to go through them again.")
        return 0
    show(f"{len(todo)} sites to set up. At each: Enter opens it, then d = done, s = skip for now, q = stop.\n")
    marked = 0
    for n, site in enumerate(todo, 1):
        show(f"[{n}/{len(todo)}] {site.name}\n  {site.url}")
        for i, step in enumerate(site.steps, 1):
            show(f"  {i}. {step}")
        first = ask("  Press Enter to open it (s = skip, q = stop): ").strip().lower()
        if first in ("q", "quit"):
            break
        if first in ("s", "skip"):
            show("")
            continue
        open_page(site.url)
        answer = ask("  When you're finished: d = done, s = skip for now, q = stop: ").strip().lower()
        if answer in ("d", "done"):
            done.add(site.id)
            marked += 1
            save_done(done)
        elif answer in ("q", "quit"):
            break
        show("")
    show(f"\nMarked done: {marked}. Alerts start arriving with the next email from each site; Gmail sync picks them up.")
    return marked


def main() -> None:
    try:
        run(redo="--all" in sys.argv[1:])
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. What you marked done is kept.")


if __name__ == "__main__":
    main()
