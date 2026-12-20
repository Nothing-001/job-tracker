"""Drive a real browser with Playwright: reach the application form, fill it per the plan, highlight what's left.

Many sites don't show the form on the job's own page. The helper waits for the page to finish drawing, clicks an
"Apply" link or button (and Workday's "Apply Manually"), and follows a new tab if the site opens one. While the
window is open it keeps watching: each time new fields appear (the next step of a multi-step form, a section that
opens after you pick a country, the form after you sign in) it fills those, and only those. A field you cleared is
never filled again.

Never clicks Next, Continue or Submit, and never touches a sign-in page: when a page asks for a password it waits for
you to sign in or create the account. The only clicks it makes are on Apply / Apply Manually (never a form's submit
button) and on the dropdowns it fills, and every click goes through _click_safely, which refuses anything that would
submit a form (a plain <button> inside a form is a submit button). It never presses a real Enter either (see
_press): in a text box a browser takes Enter as "submit this form". The browser stays open for you to review and
submit; closing it ends the run.
"""

import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from ..blocked_sites import blocked_host
from .planner import PLACEHOLDER_OPTION, FieldInfo, Plan, pick_option, plan_fill

COLLECT_JS = r"""
() => {
  const out = [];
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const textOf = el => el ? clean(el.innerText || el.textContent) : '';
  const isVisible = el => {
    const st = window.getComputedStyle(el);
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) && st.visibility !== 'hidden' && st.display !== 'none';
  };
  // Native fields, plus custom dropdowns: a button that opens a list (Workday) or a non-input combobox.
  const els = Array.from(document.querySelectorAll(
    'input, textarea, select, button[aria-haspopup="listbox"], [role="combobox"]:not(input):not(textarea)'));
  let i = 0;
  for (const el of els) {
    if (el.closest('#jt-banner, [role="listbox"]')) continue;  // our banner; the options of an open list
    const tag0 = el.tagName.toLowerCase();
    const listbox = !['input', 'textarea', 'select'].includes(tag0);
    const tag = listbox ? 'listbox' : tag0;
    let type = listbox ? 'listbox' :
      (el.getAttribute('type') || (tag === 'select' ? 'select' : tag === 'textarea' ? 'textarea' : 'text')).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search', 'password'].includes(type)) continue;
    if (tag === 'input' && ['text', ''].includes(type) && (el.getAttribute('role') === 'combobox' ||
        ['list', 'both'].includes(el.getAttribute('aria-autocomplete')) || el.closest('[data-automation-id="multiSelectContainer"]')))
      type = 'combobox';  // you type, then pick from the list it shows
    if (!isVisible(el) && type !== 'file') continue;
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    let label = '';
    if (el.id) { const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) label = textOf(l); }
    if (!label && el.getAttribute('aria-labelledby')) label = el.getAttribute('aria-labelledby').split(/\s+/).map(id => textOf(document.getElementById(id))).join(' ');
    if (!label && !listbox) label = clean(el.getAttribute('aria-label'));
    const wrap = el.closest('label');
    if (!label && wrap) label = textOf(wrap);
    const box = el.closest('.application-question, .field, .form-group, .form-field, .question, fieldset, li, [data-automation-id^="formField"]');
    let question = '';
    if (box) { const q = box.querySelector('legend, .application-label, label, .label, .text'); if (q) question = textOf(q); }
    if (!label && listbox) label = question || clean(el.getAttribute('aria-label'));
    if (!label) label = question || clean(el.getAttribute('placeholder'));
    let optionLabel = '', group = null, options = [];
    if (type === 'radio' || type === 'checkbox') {
      optionLabel = label;
      group = el.name || null;
      const fs = el.closest('fieldset');
      const legend = fs ? textOf(fs.querySelector('legend')) : '';
      label = legend || (question && question !== optionLabel ? question : label);
    }
    if (tag === 'select') options = Array.from(el.options).map(o => clean(o.text));
    el.setAttribute('data-jt-idx', String(i));
    const required = el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label);
    let value;
    if (type === 'checkbox' || type === 'radio') value = el.checked ? 'checked' : '';
    else if (type === 'file') value = '';
    else if (listbox) value = textOf(el);  // the chosen option's text, or a placeholder such as "Select One"
    else value = el.value || '';
    out.push({idx: i, tag, type, name: el.name || '', id: el.id || '', label: label.slice(0, 300), required, options, group, option_label: optionLabel, value});
    i++;
  }
  return out;
}
"""

SIGNING_IN_JS = "() => Array.from(document.querySelectorAll('input[type=password]')).some(e => e.offsetWidth || e.offsetHeight)"

BANNER_JS = r"""
(info) => {
  const old = document.getElementById('jt-banner'); if (old) old.remove();
  const d = document.createElement('div');
  d.id = 'jt-banner';
  d.style.cssText = 'position:fixed;z-index:2147483647;left:16px;right:16px;bottom:16px;background:#14161c;color:#fff;' +
    'padding:14px 18px;border-radius:12px;font:14px/1.45 system-ui,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.35)';
  const title = document.createElement('div');
  title.style.fontWeight = '600';
  title.textContent = info.title;
  d.appendChild(title);
  if (info.note) {
    const n = document.createElement('div');
    n.style.marginTop = '4px';
    n.textContent = info.note;
    d.appendChild(n);
  }
  if (info.needs.length) {
    const n = document.createElement('div');
    n.style.marginTop = '4px';
    n.textContent = 'Needs your input (outlined in orange): ' + info.needs.join(' · ');
    d.appendChild(n);
  }
  const x = document.createElement('button');
  x.textContent = '×'; x.type = 'button';
  x.style.cssText = 'position:absolute;top:6px;right:10px;background:none;border:0;color:#fff;font-size:20px;cursor:pointer';
  x.onclick = () => d.remove();
  d.appendChild(x);
  document.body.appendChild(d);
  for (const idx of info.needIdx) {
    const el = document.querySelector('[data-jt-idx="' + idx + '"]');
    if (el) { el.style.outline = '3px solid #f59e0b'; el.style.outlineOffset = '2px'; }
  }
}
"""

# Links and buttons that lead to the form. Never one that submits a form (see _click).
APPLY_TEXT = re.compile(
    r"^\s*(apply|apply now|apply online|apply for this (job|position|role)( online)?|start (your |my )?application|"
    r"i'?m interested)\s*$",
    re.I,
)
# Workday asks how to apply: by hand, so the helper fills the form (not "Autofill with Resume" or "Use My Last
# Application", which fill it from Workday's own copy).
MANUAL_TEXT = re.compile(r"^\s*apply manually\s*$", re.I)
OPTION = '[role="option"]:visible'
FIND_FORM_SECS = 15.0  # how long to wait for a slow page to show its form or its Apply button
WATCH_EVERY = 1.5  # seconds between looks for new fields while the window is open


def collect(page) -> list[FieldInfo]:
    fields: list[FieldInfo] = []
    for fi, frame in enumerate(page.frames):
        try:
            raw = frame.evaluate(COLLECT_JS)
        except Exception:
            continue  # detached or inaccessible frame
        fields += [FieldInfo(frame=fi, **f) for f in raw]
    return fields


def signing_in(page) -> bool:
    """The page asks for a password: a sign-in or create-account step, which is yours alone."""
    try:
        return bool(page.evaluate(SIGNING_IN_JS))
    except Exception:
        return False


# ------------------------------------------------------------------ reaching the form
def _form_ready(page) -> bool:
    return signing_in(page) or len([f for f in collect(page) if f.type != "file"]) >= 3


# ------------------------------------------------------------------ clicking
# Whether clicking an element would submit (or reset) the form it belongs to: a submit or image input, or a <button>
# with no type (a button's type is "submit" unless it says otherwise).
WOULD_SUBMIT_JS = "el => !!el.form && ['submit', 'image', 'reset'].includes(el.type)"


class WouldSubmit(LookupError):
    """The element would submit its form, so it isn't clicked."""


def _click_safely(loc, timeout: float = 5000) -> None:
    """The one way this helper clicks: never on something that would submit a form."""
    if loc.evaluate(WOULD_SUBMIT_JS):
        raise WouldSubmit("it would submit the form")
    loc.click(timeout=timeout)


def _click(page, pattern: re.Pattern):
    """Click the first visible link or button whose name matches, unless it would submit a form. Returns the page
    the click leads to (a new tab, if it opened one), or None when nothing matched."""
    ctx = page.context
    before = list(ctx.pages)
    for cand in page.get_by_role("link", name=pattern).all() + page.get_by_role("button", name=pattern).all():
        try:
            if not cand.is_visible():
                continue
            _click_safely(cand)
        except Exception:  # WouldSubmit, or it went away: try the next one
            continue
        page.wait_for_timeout(1500)
        opened = [p for p in ctx.pages if p not in before]
        target = opened[-1] if opened else page
        try:
            target.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:
            pass
        return target
    return None


def _goto_form(page, url: str, wait: float = FIND_FORM_SECS):
    """Open the job link and get to its application form, or to the sign-in step before it. Returns the page the
    form is on (a new tab when the Apply link opened one)."""
    page.goto(url, wait_until="domcontentloaded", timeout=45000)
    host = (urlsplit(page.url).hostname or "").lower()
    path = urlsplit(page.url).path.rstrip("/")
    if host.endswith("jobs.lever.co") and not path.endswith("/apply") and path.count("/") >= 2:
        page.goto(page.url.split("?")[0].rstrip("/") + "/apply", wait_until="domcontentloaded")
    elif host.endswith("ashbyhq.com") and not path.endswith("/application") and path.count("/") >= 2:
        page.goto(page.url.split("?")[0].rstrip("/") + "/application", wait_until="domcontentloaded")
    deadline = time.monotonic() + wait
    applied = manual = False
    while not _form_ready(page) and time.monotonic() < deadline:
        # Pages drawn by JavaScript (Workday, SuccessFactors...) show their Apply button a few seconds after loading.
        nxt = None
        if not manual and (nxt := _click(page, MANUAL_TEXT)):
            manual = True
        elif not applied and (nxt := _click(page, APPLY_TEXT)):
            applied = True
        if nxt is not None:
            page = nxt
        else:
            page.wait_for_timeout(500)
    return page


# ------------------------------------------------------------------ the keyboard
# Every key this helper sends goes through _press and _type. A real Enter in a text box submits the form the box is
# in (the browser does it by itself), so Enter is only ever sent as a script event: the page's own handlers see it
# (a search box that lists matches on Enter), but the browser takes no action of its own: it doesn't submit the form
# (a page whose own script submits on Enter still could, which no helper can prevent).
# Typed text loses its line breaks for the same reason.
_SCRIPT_ENTER = """el => { for (const type of ['keydown', 'keypress', 'keyup'])
  el.dispatchEvent(new KeyboardEvent(type, {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true,
                                            cancelable: true})); }"""


def _press(loc, key: str) -> None:
    if key == "Enter":
        loc.evaluate(_SCRIPT_ENTER)
    else:
        loc.press(key)


def _type(page, text: str) -> None:
    page.keyboard.type(re.sub(r"[\r\n]+", " ", text), delay=40)


# ------------------------------------------------------------------ filling
def _option_texts(options) -> list[str]:
    try:
        options.first.wait_for(state="visible", timeout=2500)
    except Exception:
        return []
    return [re.sub(r"\s+", " ", t).strip() for t in options.all_inner_texts()]


def _choose(frame, loc, value: str, key: str) -> None:
    """Open a custom dropdown and click the option that matches `value`; close it untouched when none does."""
    is_input = bool(loc.evaluate("el => el.tagName === 'INPUT'"))
    _click_safely(loc)  # a dropdown drawn as a plain <button> inside a form would submit it: left for you
    if is_input:
        loc.fill(value, timeout=5000)
    options = frame.locator(OPTION)
    texts = _option_texts(options)
    if not texts and is_input:
        _press(loc, "Enter")  # search boxes that list matches only after Enter (Workday's "How did you hear")
        texts = _option_texts(options)
    choice = pick_option(texts, value, key)
    if choice is None and texts and not is_input:
        _type(frame.page, value[:30])  # long lists draw only some options: typing jumps to it
        texts = _option_texts(options)
        choice = pick_option(texts, value, key)
    if choice is None:
        _press(loc, "Escape")
        if is_input:
            loc.fill("")
        raise LookupError(f"no option matching {value!r}")
    _click_safely(options.nth(texts.index(choice)))


def apply_plan(page, plan: Plan) -> tuple[int, list[str]]:
    filled, failed = 0, []
    for a in plan.actions:
        try:
            frame = page.frames[a.frame]
            loc = frame.locator(f'[data-jt-idx="{a.idx}"]')
            if a.op == "fill":
                loc.fill(a.value, timeout=5000)
            elif a.op == "select":
                loc.select_option(label=a.value, timeout=5000)
            elif a.op == "check":
                loc.check(timeout=5000, force=True)
            elif a.op == "upload":
                loc.set_input_files(a.value, timeout=10000)
            elif a.op == "choose":
                _choose(frame, loc, a.value, a.key)
            filled += 1
        except Exception:
            failed.append(a.label)
    return filled, failed


def _signature(page, f: FieldInfo) -> tuple:
    """What makes a field the same field across looks: its page, frame, kind, name, id and question."""
    return (id(page), f.frame, f.tag, f.type, f.name, f.id, f.label, f.option_label)


def _unpicked(f: FieldInfo) -> bool:
    """A custom list whose button still shows its placeholder ("Select One")."""
    return f.tag == "listbox" and bool(PLACEHOLDER_OPTION.match(f.value))


class Filler:
    """Fills each page's fields the first time they appear, and keeps the running result."""

    def __init__(self, payload: dict, result: dict, save: Callable[[], None]):
        self.payload, self.result, self.save = payload, result, save
        self.seen: set[tuple] = set()
        self.told_sign_in: set[tuple[int, str]] = set()

    def _banner(self, page, title: str, note: str = "", needs: list[str] | None = None, need_idx: list[int] | None = None) -> None:
        try:
            page.evaluate(BANNER_JS, {"title": title, "note": note, "needs": (needs or [])[:12], "needIdx": need_idx or []})
        except Exception:
            pass

    def look(self, page) -> bool:
        """One look at a page: fill the fields that weren't there before. Returns whether there were any."""
        if page.is_closed() or blocked_host(urlsplit(page.url).hostname):
            return False
        if signing_in(page):
            where = (id(page), page.url.split("?")[0])
            if where not in self.told_sign_in:
                self.told_sign_in.add(where)
                self._banner(page, "Sign in or create your account here.",
                             "Job Tracker never fills sign-in pages. Once the application form shows, it fills each "
                             "step as it appears.")
            return False
        fields = collect(page)
        fresh = [f for f in fields if _signature(page, f) not in self.seen]
        if not fresh:
            return False
        self.seen.update(_signature(page, f) for f in fresh)
        # Fields with something in them stay as they are; a custom list still showing "Select One" is empty.
        fresh = [FieldInfo(**{**f.__dict__, "value": ""}) if _unpicked(f) else f for f in fresh]
        p = self.payload
        plan = plan_fill(fresh, p.get("profile", {}), p.get("answers", []), p.get("resume_pdf"), p.get("cover_letter"))
        filled, failed = apply_plan(page, plan)
        needs = plan.needs_input + failed
        r = self.result
        r["filled"] += filled
        r["actions"] += [{"field": a.label, "key": a.key, "op": a.op} for a in plan.actions if a.label not in failed]
        r["needs_input"] += [n for n in needs if n not in r["needs_input"]]
        r["left_alone"] += [s for s in plan.sensitive if s not in r["left_alone"]]
        r.update(ok=True, url=page.url)
        self.save()
        if filled or needs:
            need_idx = [f.idx for f in fresh if f.label in needs and f.frame == 0]
            self._banner(page, f"Job Tracker filled {filled} field(s) here. Review everything, then continue or submit yourself.",
                         "It fills each new step of the form as it appears.", needs, need_idx)
        return True

    def settle(self, page, quiet: int = 2, limit: float = 10.0) -> None:
        """Look until nothing new turns up `quiet` times in a row (fields that appear after a choice, a slow page)."""
        calm, end = 0, time.monotonic() + limit
        while calm < quiet and time.monotonic() < end:
            calm = 0 if self.look(page) else calm + 1
            page.wait_for_timeout(int(WATCH_EVERY * 1000 / 3))

    def watch(self, ctx) -> None:
        """Until you close the window: fill each new step, in every tab."""
        while ctx.pages:
            for page in list(ctx.pages):
                try:
                    self.look(page)
                except Exception:
                    pass  # the page navigated or closed mid-look: the next look sees the new one
            time.sleep(WATCH_EVERY)


def run(payload: dict, wait_for_close: bool = True) -> dict:
    from playwright.sync_api import sync_playwright  # imported lazily: only needed on the machine that autofills

    result: dict = {"ok": False, "filled": 0, "actions": [], "needs_input": [], "left_alone": [], "url": payload["url"], "error": None}
    result_path = Path(payload["result_path"])

    def save() -> None:
        result_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    if blocked_host(urlsplit(payload["url"]).hostname):
        result["error"] = "This site doesn't allow automated form filling."
        save()
        return result
    with sync_playwright() as p:
        kwargs: dict = {"headless": bool(payload.get("headless")), "no_viewport": True, "args": payload.get("browser_args") or []}
        if payload.get("executable_path"):
            kwargs["executable_path"] = payload["executable_path"]
        elif payload.get("channel"):
            kwargs["channel"] = payload["channel"]
        ctx = p.chromium.launch_persistent_context(payload["profile_dir"], **kwargs)
        stay_open = wait_for_close and not payload.get("headless")
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page = _goto_form(page, payload["url"])
            if blocked_host(urlsplit(page.url).hostname):
                raise RuntimeError("The link redirected to a site that doesn't allow automated form filling.")
            filler = Filler(payload, result, save)
            filler.settle(page)
            result.update(ok=True, url=page.url)
            save()
            if stay_open:
                filler.watch(ctx)
        except Exception as e:
            result["error"] = str(e)[:500]
            save()
            if stay_open:
                while ctx.pages:  # leave the window for you even if something went wrong
                    time.sleep(1)
        finally:
            try:
                ctx.close()
            except Exception:
                pass
    return result
