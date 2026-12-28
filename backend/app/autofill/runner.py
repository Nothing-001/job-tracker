"""Drive a real browser with Playwright: find the way to the application form, fill it in, and hand over to you.

A job's link rarely opens its form. The helper goes there the way you would: past a cookie notice (it says no), through the
page of a site that only lists the job to the company's own, on through Apply and Workday's Apply Manually, into another tab
if one opens (way.py says what's next). It fills the application and nothing else (forms.py), each step as you reach it, and
never a field you've cleared.

Where it can't or may not go on, it says so, in the window and on the application's page, and waits for you: at a sign-in, at a
check whether you're a person, on a site whose terms forbid automated tools, or where no button is clearly this job's. Once
you've taken that step it goes on by itself.

It never presses Next, Continue or Submit; hands.py sees to that. The browser stays open for you to review and submit; closing it
ends the run."""

import json
import os
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from ..blocked_sites import blocked_host, hands_off
from ..job_pages import host_of, is_a_posting, likeness, posting_address, same_link, says_closed, takes_applications
from . import forms, hands
from .page import Click, Gist, clicks, fields, gist
from .planner import PLACEHOLDER_OPTION, FieldInfo, plan_fill
from .way import Step, next_step

PATIENCE = 15.0  # how long a page gets to show its form or a way there: some draw it many seconds after loading
MOST_STEPS = 8  # from the job's link to its form
LEADING_EVERY, WATCHING_EVERY = 0.5, 1.5  # seconds between looks, on the way to the form and once it's reached

# What the helper is doing, for the application's page (frontend/src/api/autofill.ts).
LOOKING, WAITING, FILLED, ENDED = "looking", "waiting", "filled", "ended"


def new_result(url: str) -> dict:
    return {"ok": False, "state": LOOKING, "note": "", "filled": 0, "actions": [], "needs_input": [], "left_alone": [], "url": url,
            "posting_url": None, "open_url": None, "error": None}


@dataclass
class _Tab:
    """What the helper knows of one tab."""

    url: str = ""
    since: float = 0.0  # when it came to this page, or last did something there
    planned: str = ""  # the step it saw on its last look: it's taken when it's still the one on the next
    applied: bool = False  # it's past the Apply button
    before: set[tuple] = field(default_factory=set)  # the fields that showed before that, and where: its search, its job alerts
    declined: int = 0  # cookie notices on this page
    said: set[str] = field(default_factory=set)  # about this page


def _kind(f: FieldInfo) -> tuple:
    return (f.tag, f.type, f.name, f.id, f.label, f.option_label)


def _placed(f: FieldInfo) -> tuple:
    """The same, with the form it's in: a job alert and the application can both have a box called Email."""
    return (*_kind(f), f.place)


def _signature(page, f: FieldInfo) -> tuple:
    """What makes a field the same field across looks: its page, frame, kind, name, id and question."""
    return (id(page), f.frame, *_kind(f))


def _unpicked(f: FieldInfo) -> bool:
    """A custom list whose button still shows its placeholder ("Select One")."""
    return f.tag == "listbox" and bool(PLACEHOLDER_OPTION.match(f.value))


class Helper:
    """Looks at the window's pages again and again: leads the way until the form is reached, and fills each part of it the first
    time it shows."""

    def __init__(self, payload: dict, result: dict, save: Callable[[], None]):
        self.payload, self.result, self.save = payload, result, save
        self.company, self.role = payload.get("company"), payload.get("role")
        self.whose = self.company or "the company"
        self.leading = True  # still on the way
        self.handed_over = False  # it has been your turn: you may be anywhere since
        self.steps = 0
        self.heading_for = ""  # the site the last step leads to
        self.tried: set[str] = set()
        self.tabs: dict[int, _Tab] = {}
        self.front: int | None = None  # the tab it leads in
        self.seen: set[tuple] = set()

    # -------------------------------------------------------------- telling you
    def _tell(self, page, title: str, note: str = "", outline: list[str] | None = None, open_url: str | None = None) -> None:
        """Say what it's waiting for, once per page, in the window and to the application's page. Again when something else came in
        between: a site can check twice. `open_url`: where you can go on without this window."""
        tab = self.tabs[id(page)]
        if title in tab.said and self.result["note"].startswith(title):
            return
        tab.said.add(title)
        self.result.update(ok=True, state=WAITING, note=f"{title} {note}".strip(), url=page.url, open_url=open_url)
        self.save()
        if not blocked_host(host_of(page.url)):
            hands.say(page, title, note, outline=outline)

    def _yours(self, page, title: str, note: str = "", outline: list[str] | None = None, open_url: str | None = None) -> None:
        """From here on it's your turn: it leads again once you've reached another page about this job."""
        self.leading, self.handed_over = False, True
        self._tell(page, title, note, outline, open_url)

    def _under_way(self, state: str, page) -> None:
        """What it was waiting for is behind you."""
        self.result.update(ok=True, state=state, note="", url=page.url, open_url=None, error=None)
        self.save()

    def _not_opened(self, page) -> None:
        """The browser shows its own "can't reach this page"."""
        self.leading, self.handed_over = False, True
        self.result.update(ok=True, state=WAITING, url=page.url, note=f"{self.heading_for or 'The page it leads to'} can't be reached right now. "
                           "Press Refresh in the window to try again, or come back to it later.")
        self.save()

    # -------------------------------------------------------------- one look
    def look(self, page) -> bool:
        """One look at a page. Returns whether something was done there."""
        if not page.is_closed() and page.url.startswith("chrome-error:") and self.front == id(page) and self.leading:
            self._not_opened(page)
        if page.is_closed() or not page.url.startswith(("http://", "https://")):
            return False
        tab = self._tab_of(page)
        host = host_of(page.url)
        if blocked_host(host):
            if self.front == id(page) and not self.result["filled"]:
                self._yours(page, f"This leads to {host}, which doesn't allow automated tools.",
                            "Open it in your own browser, not in this window.", open_url=page.url)
            return False
        if hands_off(host):
            if self.front == id(page):
                self._yours(page, f"Press Apply here yourself: {host}'s terms don't allow automated tools.",
                            f"The form is filled in once you're on {self.whose}'s own site.")
            return False
        now = gist(page)
        there = fields(page, self.company)
        if forms.is_bot_check(now):
            self._tell(page, f"{host} wants to know whether you're a person.",
                       "Answer it yourself: Job Tracker goes on after that. If it keeps asking, apply in your own browser.", open_url=page.url)
            tab.since = time.monotonic()
            return False
        if forms.is_sign_in(page.url, now, there):
            self._tell(page, f"Sign in or create your account on {host} yourself.",
                       "Job Tracker never fills in sign-in pages. Once the application form shows, it fills in each step as it appears.")
            self.tried.clear()  # the site may send you back to the job, to press Apply again, or to a page of its own
            self.handed_over = True
            tab.since = time.monotonic()
            return False
        if self._fill(page, tab, there):
            return True
        return self.leading and self.front == id(page) and self._lead(page, tab, now)

    def _tab_of(self, page) -> _Tab:
        """The tab this page is in, brought up to date. It leads in the tab it began in, or that its Apply opened. Once it has been
        your turn, it's the one where you go on: until then a new tab is an ad's."""
        tab = self.tabs.setdefault(id(page), _Tab())
        if self.front is None:
            self.front = id(page)
        if tab.url != page.url:
            tab.url, tab.since, tab.planned, tab.said, tab.declined = page.url, time.monotonic(), "", set(), 0
            if self.handed_over and not self.result["filled"]:
                self.front, self.leading = id(page), self.steps < MOST_STEPS
            if self.front == id(page):
                self._note_the_posting(page.url)
        return tab

    def _note_the_posting(self, url: str) -> None:
        """Keep the address of the company's own posting, when a page that only lists the job has led there."""
        if self.result["posting_url"] is None and takes_applications(url, self.company) and is_a_posting(url, self.role, self.company) \
                and not takes_applications(self.payload["url"], self.company):
            self.result["posting_url"] = posting_address(url)
            self.save()

    # -------------------------------------------------------------- filling
    def _fill(self, page, tab: _Tab, there: list[FieldInfo]) -> bool:
        """Fill the application's fields that weren't there before. Returns whether there were any."""
        new = [f for f in there if _placed(f) not in tab.before]
        asked = forms.application(new or there, page.url, takes_applications(page.url, self.company), tab.applied and bool(new))
        if not asked:
            return False
        tab.applied, self.leading = True, False
        fresh = [f for f in asked if _signature(page, f) not in self.seen]
        if not fresh:
            return False
        self.seen.update(_signature(page, f) for f in fresh)
        hands.decline_cookies(page)
        # Fields with something in them stay as they are; a custom list still showing "Select One" is empty.
        fresh = [FieldInfo(**{**f.__dict__, "value": ""}) if _unpicked(f) else f for f in fresh]
        p = self.payload
        plan = plan_fill(fresh, p.get("profile", {}), p.get("answers", []), p.get("resume_pdf"), p.get("cover_letter"))
        filled, failed = hands.carry_out(page, plan)
        needs = plan.needs_input + failed
        r = self.result
        r["filled"] += filled
        r["actions"] += [{"field": a.label, "key": a.key, "op": a.op} for a in plan.actions if a.label not in failed]
        r["needs_input"] += [n for n in needs if n not in r["needs_input"]]
        r["left_alone"] += [s for s in plan.sensitive if s not in r["left_alone"]]
        self._under_way(FILLED, page)
        if filled or needs:
            outline = [f'[data-jt-idx="{f.idx}"]' for f in fresh if f.label in needs and f.frame == 0]
            hands.say(page, f"Job Tracker filled {filled} field(s) here. Review everything, then continue or submit yourself.",
                      "It fills each new step of the form as it appears.", needs, outline)
        return True

    # -------------------------------------------------------------- finding the way
    def _lead(self, page, tab: _Tab, now: Gist) -> bool:
        """Take the next step towards the form. Returns whether it did."""
        if self.handed_over and not self._about_the_job(page.url, now):
            return False  # you're looking at something else
        if self.result["state"] != LOOKING or self.result["error"]:  # you've passed the check, or signed in
            self._under_way(LOOKING, page)
        if tab.declined < 3 and hands.decline_cookies(page):
            tab.declined += 1
            return True
        host, waited = host_of(page.url), time.monotonic() - tab.since
        if forms.refuses(now):
            self._yours(page, f"{host} refuses this browser window.", "Open the job in your own browser instead.", open_url=page.url)
            return False
        if says_closed(now.top, now.text):
            if waited > 1:  # not a page that says so while it loads
                self._yours(page, f"{host} says this job isn't open any more.")
            return False
        step = next_step(clicks(page, self.company), page.url, self.company, self.role, self.tried)
        if step is None or (step.do == "yours" and waited < PATIENCE / 3):  # a better way may still be drawn
            if waited >= PATIENCE:
                self._yours(page, f"No Apply button on {host} is clearly this job's.",
                            "Go to the application form yourself, in this window: it's filled in once it shows.")
            return False
        if tab.planned != step.key:
            tab.planned = step.key
            return False
        return self._take(page, tab, step)

    def _about_the_job(self, url: str, now: Gist) -> bool:
        return forms.says_applying(url) or max(likeness(t, self.role, self.company) for t in (now.top, url)) >= 0.6

    def _take(self, page, tab: _Tab, step: Step) -> bool:
        self.tried.add(step.key)
        tab.planned = ""
        if step.do == "yours":
            if step.url:
                self._yours(page, f"This listing leads to {host_of(step.url)}, which doesn't allow automated tools.",
                            "Open it in your own browser, not in this window.", open_url=step.url)
            elif step.click:
                self._point_at(page, step.click)
            return False
        self.steps += 1
        if self.steps > MOST_STEPS:
            self._yours(page, "This is taking more steps than it should.", "Go to the application form yourself: it's filled in once it shows.")
            return False
        # Past the company's own Apply button, what comes next is the application.
        tab.applied = tab.applied or (step.click is not None and takes_applications(page.url, self.company))
        self.heading_for = host_of(step.url or (step.click.url if step.click else ""))
        if step.do == "go":
            self._open(page, step.url)
        elif step.click:
            self._press(page, step.click)
        tab.since = time.monotonic()
        return True

    def _point_at(self, page, c: Click) -> None:
        self._yours(page, f"Press “{c.text}” yourself (outlined in orange).", "The application form is filled in once it shows.",
                    [f'[data-jt-way="{c.idx}"]'])

    @staticmethod
    def _open(page, url: str) -> None:
        try:
            page.goto(url, referer=page.url, wait_until="domcontentloaded", timeout=45000)
        except Exception:
            pass  # a page that's slow, or that sends you elsewhere meanwhile: the next look sees where it is

    def _press(self, page, c: Click) -> None:
        """Press Apply, and see what comes of it: a tab of its own, another page, something on this page, or nothing."""
        before, was, shows = list(page.context.pages), page.url, hands.what_shows(page)
        tab = self.tabs[id(page)]
        tab.before |= {_placed(f) for f in fields(page, self.company)}
        coming: list[str] = []

        def note(request) -> None:
            if request.is_navigation_request() and request.frame == page.main_frame:
                coming.append(request.url)

        page.on("request", note)
        try:
            pressed = hands.press_apply(page, c)
            for _ in range(8 if pressed else 0):
                page.wait_for_timeout(400)
                opened = [p for p in page.context.pages if p not in before]
                if opened:
                    self.front = id(opened[-1])
                    self.tabs[self.front] = _Tab(since=time.monotonic(), applied=True, before=set(tab.before))
                    return
                if coming:  # some take half a minute (Siemens)
                    page.wait_for_load_state("domcontentloaded", timeout=45000)
                    return
                if page.url != was or hands.what_shows(page) != shows:
                    return
        except hands.WouldSubmit:
            return self._point_at(page, c)
        finally:
            page.remove_listener("request", note)
        if c.link and not same_link(c.url, was):  # a dead press: open where the link leads
            self._open(page, c.url)

    # -------------------------------------------------------------- the whole run
    def start(self, page) -> None:
        page.goto(self.payload["url"], wait_until="domcontentloaded", timeout=45000)

    def look_around(self, ctx) -> bool:
        """One look at every tab. Returns whether something was done in one of them."""
        done = False
        for page in list(ctx.pages):
            try:
                done = self.look(page) or done
            except Exception as e:
                # The page navigated or closed mid-look: the next look sees the new one. Anything else is a fault, for autofill.log.
                if not type(e).__module__.startswith("playwright"):
                    traceback.print_exc()
        return done

    def settle(self, ctx, limit: float = 60.0, quiet: int = 3) -> None:
        """Look until the form is reached, or it's your turn, and nothing new turns up `quiet` times in a row (fields that appear
        after a choice, a slow page)."""
        calm, end = 0, time.monotonic() + limit
        while ctx.pages and time.monotonic() < end and (calm < quiet or (self.leading and self.result["state"] != WAITING)):
            calm = 0 if self.look_around(ctx) else calm + 1
            time.sleep(LEADING_EVERY)

    def watch(self, ctx) -> None:
        """Until you close the window: lead and fill, in every tab."""
        while ctx.pages:
            self.look_around(ctx)
            time.sleep(LEADING_EVERY if self.leading else WATCHING_EVERY)


def _saver(result: dict, path: Path) -> Callable[[], None]:
    """Writes the result whole or not at all: the app reads it every few seconds."""
    def save() -> None:
        part = path.with_suffix(".part")
        part.write_text(json.dumps(result, indent=2), encoding="utf-8")
        for _ in range(20):
            try:
                os.replace(part, path)
                return
            except PermissionError:  # Windows: it's being read this very moment
                time.sleep(0.05)
    return save


def _browser(p, payload: dict):
    kwargs: dict = {"headless": bool(payload.get("headless")), "no_viewport": True, "args": payload.get("browser_args") or []}
    if payload.get("executable_path"):
        kwargs["executable_path"] = payload["executable_path"]
    elif payload.get("channel"):
        kwargs["channel"] = payload["channel"]
    return p.chromium.launch_persistent_context(payload["profile_dir"], **kwargs)


def run(payload: dict, wait_for_close: bool = True) -> dict:
    from playwright.sync_api import sync_playwright  # imported lazily: only needed on the machine that fills forms

    result = new_result(payload["url"])
    save = _saver(result, Path(payload["result_path"]))
    if blocked_host(host_of(payload["url"])):
        result.update(state=ENDED, error="This site doesn't allow automated form filling.")
        save()
        return result
    save()
    with sync_playwright() as p:
        try:
            ctx = _browser(p, payload)
        except Exception as e:
            traceback.print_exc()
            # One window at a time can use the profile you're signed in with.
            taken = "existing browser session" in str(e) or "already in use" in str(e)
            result.update(state=ENDED, error="The window for another application is still open. Close it, then press Fill application again."
                          if taken else f"The browser window didn't open: {str(e).splitlines()[0][:300]}")
            save()
            return result
        helper = Helper(payload, result, save)
        try:
            try:
                helper.start(ctx.pages[0] if ctx.pages else ctx.new_page())
            except Exception as e:  # no connection, or a very slow site: the window stays, and you can go on in it
                result.update(state=WAITING, error=f"The job's page didn't open: {str(e).splitlines()[0][:300]}")
                save()
            if wait_for_close and not payload.get("headless"):
                helper.watch(ctx)
            else:
                helper.settle(ctx)
        finally:
            result["state"] = ENDED
            save()
            try:
                ctx.close()
            except Exception:
                pass
    return result
