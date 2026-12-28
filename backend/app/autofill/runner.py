"""Drive a real browser with Playwright: find the way to the application form, fill it in, and hand over to you.

A job's link rarely opens its form. The helper goes there the way you would: past a cookie notice (it says no), through the
page of a site that only lists the job to the company's own, on through Apply and Workday's Apply Manually, into another tab
if one opens (way.py says what's next). It fills the application, the form that makes you an account for it, and nothing else
(forms.py): each step as you reach it, never a field you've cleared, and never a password.

It types only where it's known whose page that is: the company's own, one that the company's page leads to, or the link you gave.
Anybody can make a Google form, or a page with a form on it. When only a listing leads to one, it asks you first.

Where it can't or may not go on, it says so, in the window and on the application's page, and waits for you: at a sign-in, at the
password of a new account, at a check whether you're a person, on a site whose terms forbid automated tools, or where no button is clearly this job's. Once
you've taken that step it goes on by itself.

It never presses Next, Continue or Submit; hands.py sees to that. The browser stays open for you to review and submit; closing it
ends the run."""

import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from ..blocked_sites import blocked_host, hands_off
from ..job_pages import (
    anybodys_form,
    host_of,
    is_a_posting,
    likeness,
    posting_address,
    same_link,
    says_closed,
    takes_applications,
)
from . import forms, handover, hands
from .drafts import rule_on_ai
from .left_to_you import LeftToYou, mark
from .page import Click, Gist, clicks, fields, gist, words
from .planner import FieldInfo, plan_fill
from .questions import PLACEHOLDER_OPTION
from .way import Step, next_step

PATIENCE = 15.0  # how long a page gets to show its form or a way there: some draw it many seconds after loading
MOST_STEPS = 8  # from the job's link to its form
LEADING_EVERY, WATCHING_EVERY = 0.5, 1.5  # seconds between looks, on the way to the form and once it's reached

# What the helper is doing, for the application's page (frontend/src/api/autofill.ts).
LOOKING, WAITING, FILLED, ENDED = "looking", "waiting", "filled", "ended"
BY_AI = ("ai_answer", "cover_letter")  # what goes into a form that the AI wrote (planner.Action.key)


def new_result(url: str) -> dict:
    return {"ok": False, "state": LOOKING, "note": "", "asks": False, "filled": 0, "actions": [], "needs_input": [], "left_alone": [],
            "open": [], "ai_rule": "", "by_ai": [], "written": [], "put_in": {}, "url": url, "posting_url": None, "open_url": None, "error": None}


@dataclass
class _Tab:
    """What the helper knows of one tab."""

    url: str = ""
    sure: bool = False  # it's known whose page this is (Helper._whose)
    since: float = 0.0  # when it came to this page, or last did something there
    planned: str = ""  # the step it saw on its last look: it's taken when it's still the one on the next
    applied: bool = False  # it's past the Apply button
    before: set[tuple] = field(default_factory=set)  # the fields that showed before that, and where: its search, its job alerts
    joining: bool = False  # it has filled in this page's form for a new account
    filled: int = 0  # fields of the application that it has filled in here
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
    """A list that still shows its placeholder ("Select One")."""
    return f.tag in ("listbox", "select") and bool(PLACEHOLDER_OPTION.match(f.value))


class Helper:
    """Looks at the window's pages again and again: leads the way until the form is reached, and fills each part of it the first
    time it shows."""

    def __init__(self, payload: dict, result: dict, save: Callable[[], None]):
        self.payload, self.result, self.save = payload, result, save
        result["ai_rule"] = payload.get("ai_rule") or ""  # what the job's own text says about AI in an application
        self.company, self.role = payload.get("company"), payload.get("role")
        self.whose = self.company or "the company"
        self.leading = True  # still on the way
        self.handed_over = False  # it has been your turn: you may be anywhere since
        self.steps = 0
        self.heading_for = ""  # the site the last step leads to
        self.tried: set[str] = set()
        self.tabs: dict[int, _Tab] = {}
        self.front: int | None = None  # the tab it leads in
        self.seen: set[tuple] = set()  # the application's fields that it has dealt with
        self.seen_joining: set[tuple] = set()  # those of a form for a new account, which can have the very same boxes
        self.asking: tuple[int, str] | None = None  # the tab and the site of the form it asks about
        self.last_sign = 0.0
        self.left: list[FieldInfo] = []  # the fields that it has just left to you
        self.yes = Path(payload["yes_path"]) if payload.get("yes_path") else None  # there once you've said that it's theirs
        self.leftover = LeftToYou(self.company, result, save, _signature, payload.get("answer_files"), bool(payload.get("writes")))

    # -------------------------------------------------------------- telling you
    def _tell(self, page, title: str, note: str = "", outline: list[hands.Mark] | None = None, open_url: str | None = None, asks: bool = False,
              needs: list[str] | None = None) -> None:
        """Say what it's waiting for, once per page, in the window and to the application's page. Again when something else came in
        between: a site can check twice. Only the tab where you go on has a say, not a sign-in that you've left open in another.
        `open_url`: where you can go on without this window. `asks`: it's a question that you answer on the application's page, where
        the site's own scripts can't press anything. `needs`: the questions on this page that are yours."""
        tab = self.tabs[id(page)]
        if self.front != id(page) or (title in tab.said and self.result["note"].startswith(title) and not needs):
            return
        tab.said.add(title)
        self.result.update(ok=True, state=WAITING, note=f"{title} {note}".strip(), asks=asks, url=page.url, open_url=open_url)
        self.save()
        if not blocked_host(host_of(page.url)):
            hands.say(page, title, note, needs, outline)

    def _yours(self, page, title: str, note: str = "", outline: list[hands.Mark] | None = None, open_url: str | None = None) -> None:
        """From here on it's your turn: it leads again once you've reached another page about this job."""
        self.leading, self.handed_over = False, True
        self._tell(page, title, note, outline, open_url)

    def _under_way(self, state: str, page) -> None:
        """What it was waiting for is behind you."""
        self.result.update(ok=True, state=state, note="", asks=False, url=page.url, open_url=None, error=None)
        self.save()

    def _not_opened(self, page) -> None:
        """The browser shows its own "can't reach this page"."""
        self.leading, self.handed_over = False, True
        self.result.update(ok=True, state=WAITING, asks=False, url=page.url, note=f"{self.heading_for or 'The page it leads to'} can't be reached "
                           "right now. Press Refresh in the window to try again, or come back to it later.")
        self.save()

    # -------------------------------------------------------------- whose page it is
    def _theirs(self, url: str) -> bool:
        """The company's own page, or its hiring platform's."""
        return takes_applications(url, self.company) and not anybodys_form(url)

    def _whose(self, tab: _Tab, url: str) -> bool:
        """Whether it's known whose page a tab has come to. The company's own is, and so is the one it leads to, with the steps
        after that. What a listing leads to isn't. A sign-in on the way changes nothing, not even Google's for a job at Google."""
        if forms.signs_you_in(url):
            return tab.sure
        if self._theirs(url):
            return True
        if not tab.url or host_of(tab.url) == host_of(url) or forms.signs_you_in(tab.url):
            return tab.sure
        return self._theirs(tab.url)

    def _said_yes(self, page, tab: _Tab) -> bool:
        """You've looked at the form it asked about, and said on the application's page that it's theirs."""
        if self.asking != (id(page), host_of(page.url)) or self.yes is None or not self.yes.exists():
            return False
        self.yes.unlink(missing_ok=True)
        tab.sure, self.asking = True, None
        return True

    def _ask(self, page) -> None:
        """An application form that anybody could have made. It's open in front of you; nothing is typed before you say so."""
        host = host_of(page.url)
        if self.asking != (id(page), host) and self.yes:
            self.yes.unlink(missing_ok=True)  # that was about another form
        self.asking, self.leading, self.handed_over = (id(page), host), False, True
        why = "anybody can make such a form" if anybodys_form(page.url) else f"Job Tracker doesn't know {host} as theirs"
        self._tell(page, f"Is this form really {self.whose}'s?", f"Only a listing of the job leads here, and {why}. If it's theirs, press “It's theirs, "
                   "fill it in” on the application's page in Job Tracker. If you aren't sure, close the window with the form.", asks=True)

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
        news = self._answers_for(page, tab, there)
        if forms.is_bot_check(now):
            self._tell(page, f"{host} wants to know whether you're a person.",
                       "Answer it yourself: Job Tracker goes on after that. If it keeps asking, apply in your own browser.", open_url=page.url)
            tab.since = time.monotonic()
            return False
        asked, join = self._forms_on(page, tab, there)
        signing_in = forms.is_sign_in(page.url, now, there, asked or join)
        if asked and not signing_in and (tab.sure or self._said_yes(page, tab)):
            return self._fill(page, tab, asked) or news
        if self.front != id(page):
            return False
        if signing_in:
            new_here = "No account there yet? Open its sign-up form in this window: that's filled in for you, except for the password. " if tab.sure else ""
            self._tell(page, f"Sign in or create your account on {host} yourself.",
                       f"Job Tracker never fills in a sign-in. {new_here}Once the application form shows, it fills in each step as it appears.")
            self._after_the_door(tab)
            return False
        if join and (tab.applied or tab.joining or not self.leading or time.monotonic() - tab.since >= PATIENCE / 3):
            return self._join(page, tab, join)  # on the job's own page, Apply comes first
        if self.leading and self._lead(page, tab, now):
            return True
        if asked and (not self.leading or time.monotonic() - tab.since >= PATIENCE / 3):
            self._ask(page)  # by now, a way on to the company's own page would have shown
        return False

    def _tab_of(self, page) -> _Tab:
        """The tab this page is in, brought up to date. It leads in the tab it began in, or that its Apply opened. Once it has been
        your turn, it's the one where you go on: until then a new tab is an ad's."""
        if id(page) not in self.tabs:
            by = self.tabs.get(id(page.opener()))  # the page whose link opened it, if there is one
            self.tabs[id(page)] = _Tab(url=by.url, sure=by.sure) if by else _Tab()
        tab = self.tabs[id(page)]
        if self.front is None:
            self.front = id(page)
        if tab.url != page.url:
            tab.sure = self._whose(tab, page.url)
            tab.url, tab.since, tab.planned, tab.said, tab.joining, tab.declined = page.url, time.monotonic(), "", set(), False, 0
            tab.filled = 0
            if self.handed_over and not self.result["filled"]:
                self.front, self.leading = id(page), self.steps < MOST_STEPS
            if self.front == id(page):
                self._note_the_posting(page.url)
        return tab

    def _note_the_posting(self, url: str) -> None:
        """Keep the address of the company's own posting, when a page that only lists the job has led there."""
        if self.result["posting_url"] is None and self._theirs(url) and is_a_posting(url, self.role, self.company) \
                and not takes_applications(self.payload["url"], self.company):
            self.result["posting_url"] = posting_address(url)
            self.save()

    # -------------------------------------------------------------- filling
    def _forms_on(self, page, tab: _Tab, there: list[FieldInfo]) -> tuple[list[FieldInfo], list[FieldInfo]]:
        """The application's fields, and those of a form that makes you an account, of the fields that weren't there before Apply was
        pressed. An application can do both: where your resume goes in as well, it's all one."""
        new = [f for f in there if _placed(f) not in tab.before]
        asked = forms.application(new or there, page.url, takes_applications(page.url, self.company), tab.applied and bool(new))
        join = forms.sign_up(new) if tab.sure else []
        if join and any(f.type == "file" for f in asked):
            return asked + [f for f in join if f not in asked], []
        return ([] if join else asked), join

    def _fill(self, page, tab: _Tab, asked: list[FieldInfo]) -> bool:
        """Fill in a part of the application. Returns whether there was something new in it. Once some of it is filled in, the helper
        presses nothing any more: a button called Apply could hand it in."""
        tab.applied, self.leading = True, False
        done = self._put_in(page, asked, self.seen)
        if done is None:
            return False
        filled, needs, _ = done
        if filled:
            self.front = id(page)
        self.result["filled"] += filled
        tab.filled += filled
        self.leftover.add(page, [f for f in self.left if f.label in needs], asked)
        self._under_way(FILLED, page)
        if filled or needs:
            self._sum_up(page, tab, asked)
        return True

    def _answers_for(self, page, tab: _Tab, there: list[FieldInfo]) -> bool:
        """Put in the answers that have come for what was left to you on this page. Returns whether any did."""
        news = self.leftover.look(page, there, tab.sure)
        if news:
            self._sum_up(page, tab, there)
        return news

    def _sum_up(self, page, tab: _Tab, there: list[FieldInfo]) -> None:
        """The note on a part of the application: what was filled in, what the AI has written or is writing, and what's yours."""
        s, rule, in_it = self.leftover.on(page, there), self.result["ai_rule"], self.result["by_ai"]
        title, note = f"Job Tracker filled {tab.filled} field(s) here. Review everything, then continue or submit yourself.", "It fills each new step of the form as it appears."
        if s.written:
            title = f"Read what the AI wrote before you submit: {s.written} answer(s), outlined in blue."
            note = f"It's from your resume and your facts. Change what you like. Job Tracker filled {tab.filled} other field(s) here: review them, too."
        if s.in_one_line:
            note += " What's longer than its box is easier to read on the application's page in Job Tracker."
        if s.waiting:
            note += f" For {s.waiting} of the rest, the AI has an answer on the application's page in Job Tracker: read it there, then press Put it in."
        if s.coming:
            note = f"The AI is writing {s.coming} long answer(s) from your resume and your facts. That takes up to a minute, and they come in here by themselves."
        if rule:
            note = f"They have a rule about AI: “{rule}” So Job Tracker's AI writes nothing here. If an AI helped with your resume, that counts, too." + (
                f" From before it said so, this is in already: {', '.join(in_it)}. Put your own there." if in_it else "")
        hands.say(page, title, note, s.yours, s.marks, s.written_marks)

    def _join(self, page, tab: _Tab, form: list[FieldInfo]) -> bool:
        """Fill in the form that makes you an account on their site. The password, the terms and the button are yours. It isn't the
        application, and isn't counted as it: the way goes on after it, as it does after a sign-in."""
        tab.joining = True
        done = self._put_in(page, form, self.seen_joining)
        _, needs, outline = done or (0, [], [])
        self._tell(page, f"Create your account on {host_of(page.url)}.",
                   "Job Tracker has filled in what it knows. Choose the password, fill in what else is outlined in orange, and press the button "
                   f"yourself.{'' if self.result['filled'] else ' The application comes after that.'}", outline, needs=needs)
        self._after_the_door(tab)
        return done is not None

    def _after_the_door(self, tab: _Tab) -> None:
        """Once you're in, the site may send you back to the job, to press Apply again, or to a page of its own."""
        self.tried.clear()
        self.handed_over = True
        tab.since = time.monotonic()

    def _put_in(self, page, asked: list[FieldInfo], seen: set[tuple]) -> tuple[int, list[str], list[hands.Mark]] | None:
        """Fill in the fields it hasn't `seen` yet. Returns how many, what's left for you, and where on the page that is, or None when
        there was nothing new."""
        fresh = [f for f in asked if _signature(page, f) not in seen]
        if not fresh:
            return None
        seen.update(_signature(page, f) for f in fresh)
        hands.decline_cookies(page)
        # Fields with something in them stay as they are; a list still showing "Select One" is empty.
        fresh = [FieldInfo(**{**f.__dict__, "value": ""}) if _unpicked(f) else f for f in fresh]
        plan = plan_fill(fresh, self.payload.get("profile", {}), *self._to_put_in(page, asked), bool(self.payload.get("at_home")))
        filled, failed = hands.carry_out(page, plan)
        needs = plan.needs_input + failed
        self.left = plan.left + [f for f in fresh if f.label in failed and f not in plan.left]
        r = self.result
        r["actions"] += [{"field": a.label, "key": a.key, "op": a.op} for a in plan.actions if a.label not in failed]
        r["by_ai"] += [a.label for a in plan.actions if a.label not in failed and (a.key in BY_AI or (a.key == "resume" and self.payload.get("tailored")))]
        r["left_alone"] += [s for s in plan.sensitive if s not in r["left_alone"]]
        return filled, needs, [mark(f) for f in fresh if f.label in needs]

    def _to_put_in(self, page, asked: list[FieldInfo]) -> tuple[list[dict], str | None, str | None]:
        """Your saved answers, your resume and the cover letter. When they have a rule on AI in applications, which stands in a question or beside
        it, nothing goes in that the AI wrote. It's looked for before anything is typed; what was in by then, the card names."""
        p, r = self.payload, self.result
        r["ai_rule"] = r["ai_rule"] or rule_on_ai("\n".join([*(f.label for f in asked), words(page, self.company)]))
        if not r["ai_rule"]:
            return p.get("answers", []), p.get("resume_pdf"), p.get("cover_letter")
        return [a for a in p.get("answers", []) if not a.get("by_ai")], None if p.get("tailored") else p.get("resume_pdf"), None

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
                    [(c.frame, f'[data-jt-way="{c.idx}"]')])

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
                    self.tabs[self.front] = _Tab(url=was, sure=tab.sure, since=time.monotonic(), applied=True, before=set(tab.before))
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

    def alive(self) -> None:
        """A sign of life for the app, which can't tell otherwise whether the window is still open (launch.SILENT)."""
        if time.monotonic() - self.last_sign > 10:
            self.last_sign = time.monotonic()
            self.save()

    # -------------------------------------------------------------- the whole run
    def start(self, page) -> None:
        self.tabs[id(page)] = _Tab(sure=bool(self.payload.get("yours")))
        page.goto(self.payload["url"], wait_until="domcontentloaded", timeout=45000)

    def look_around(self, ctx) -> bool:
        """One look at every tab. Returns whether something was done in one of them."""
        done = False
        self.leftover.only_on(ctx.pages)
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
            self.alive()
            time.sleep(LEADING_EVERY if self.leading else WATCHING_EVERY)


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
    save = partial(handover.write, Path(payload["result_path"]), result)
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
