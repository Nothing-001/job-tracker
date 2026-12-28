"""Everything the helper does to a page goes through here: pressing, typing, picking, uploading, and the note it leaves at the
bottom. It never presses something that would submit a form, never types a password, and never sends a real Enter: in a text box a
browser takes that as "submit this form"."""

import re

from .page import Click, FieldInfo
from .planner import Plan
from .questions import pick_option, to_search_for

# ------------------------------------------------------------------ pressing
# Whether pressing an element would submit (or reset) the form it belongs to: a submit or image input, or a <button> with no
# type (a button's type is "submit" unless it says otherwise).
WOULD_SUBMIT_JS = "el => !!el.form && ['submit', 'image', 'reset'].includes(el.type)"


class WouldSubmit(LookupError):
    """The element would submit its form, so it isn't pressed."""


def click_safely(loc, timeout: float = 5000) -> None:
    """The one way this helper presses anything: never something that would submit a form."""
    if loc.evaluate(WOULD_SUBMIT_JS):
        raise WouldSubmit("it would submit the form")
    loc.click(timeout=timeout)


def press_apply(page, c: Click) -> bool:
    """Press an Apply button, also under a cookie notice that offers no "no". Returns whether it was pressed; raises WouldSubmit
    when it belongs to a form."""
    loc = page.frames[c.frame].locator(f'[data-jt-way="{c.idx}"]')
    try:
        click_safely(loc, timeout=2500)
    except WouldSubmit:
        raise
    except Exception:  # something lies over it, or it moves
        try:
            loc.evaluate("el => el.click()")
        except Exception:
            return False
    return True


def what_shows(page) -> int | None:
    """How many boxes, dialogs and frames show: whether a press did something on the page."""
    try:
        return page.evaluate("() => [...document.querySelectorAll('input, select, textarea, dialog, [role=dialog], [role=alertdialog], iframe')]"
                             ".filter(e => e.offsetWidth || e.getClientRects().length).length")
    except Exception:
        return None  # it's on its way to another page


# The "no" of a cookie notice, never the "yes". Some words are said of cookies only: "Reject all", "Only necessary", "Continue
# without accepting". A bare "Decline" can also be the answer to a job's own privacy statement, inside its form.
_OF_COOKIES = (
    r"^\W*(?:reject|decline|deny|refuse) (?:(?:all|optional|non[- ]?essential|additional)(?: cookies?)?|cookies?)\W*$"
    r"|^\W*(?:accept |use |allow )?(?:only )?(?:strictly )?(?:necessary|essential|required)(?: cookies| technologies)?(?: only)?\W*$"
    r"|^\W*continue without (?:accepting|agreeing|consent)\W*$|^\W*tout refuser\W*$|^\W*continuer sans accepter\W*$"
    r"|^\W*alles? ablehnen\W*$|^\W*nur (?:notwendige|erforderliche)\b.{0,20}$")
_BARE_NO = r"^\W*(?:reject|decline|deny|refuse|disagree|refuser|ablehnen)\W*$"
_FIND_NO_JS = r"""
([ofCookies, bareNo]) => {
  const sure = new RegExp(ofCookies, 'i'), bare = new RegExp(bareNo, 'i');
  const walk = root => { for (const el of root.querySelectorAll('*')) {
    if (el.shadowRoot && walk(el.shadowRoot)) return true;
    if (!el.matches('button, a, [role="button"], input[type="button"]') || el.hasAttribute('data-jt-no')) continue;
    const says = (el.innerText || el.value || el.getAttribute('aria-label') || '').trim();
    if (!sure.test(says) && !bare.test(says)) continue;
    if (!(el.offsetWidth || el.getClientRects().length) || getComputedStyle(el).visibility === 'hidden') continue;
    // In a part of the page that speaks of cookies; for a bare "Decline" a small one, that's neither the page nor a form.
    for (let at = el.parentElement || root.host, n = 0; at && n < 10; at = at.parentElement || at.getRootNode().host, n++) {
      const text = at.innerText || '';
      if (text.length > (sure.test(says) ? 3000 : 1500)) break;
      if (!sure.test(says) && at.matches('html, body, main, form, [role="main"]')) break;
      if ((sure.test(says) ? /cookie|consent|einwilligung|traceurs?/i : /cookie/i).test(text)) { el.setAttribute('data-jt-no', '1'); return true; }
    }
  } return false; };
  return walk(document);
}
"""


def decline_cookies(page) -> bool:
    """Say no to a cookie notice, which covers the Apply button on many careers sites. Returns whether there was one."""
    try:
        if not page.evaluate(_FIND_NO_JS, [_OF_COOKIES, _BARE_NO]):
            return False
        click_safely(page.locator('[data-jt-no="1"]').last, timeout=2000)
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ the keyboard
# Enter is only ever sent as a script event: the page's own handlers see it (a search box that lists matches on Enter), but the
# browser takes no action of its own: it doesn't submit the form (a page whose own script submits on Enter still could, which
# no helper can prevent). Typed text loses its line breaks for the same reason.
_SCRIPT_ENTER = """el => { for (const type of ['keydown', 'keypress', 'keyup'])
  el.dispatchEvent(new KeyboardEvent(type, {key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true,
                                            cancelable: true})); }"""


def press_key(loc, key: str) -> None:
    if key == "Enter":
        loc.evaluate(_SCRIPT_ENTER)
    else:
        loc.press(key)


def type_text(page, text: str) -> None:
    page.keyboard.type(re.sub(r"[\r\n]+", " ", text), delay=40)


# ------------------------------------------------------------------ filling
_OPTION = '[role="option"]:visible'


def _option_texts(options, timeout: float = 2500) -> list[str]:
    try:
        options.first.wait_for(state="visible", timeout=timeout)
    except Exception:
        return []
    return [re.sub(r"\s+", " ", t).strip() for t in options.all_inner_texts()]


def choose(frame, loc, says: list[tuple[str, str]]) -> None:
    """Open a custom dropdown and press the option that says one of these answers (each with whose it is, for pick_option), the first
    that one does. Close it untouched when none does."""
    is_input = bool(loc.evaluate("el => el.tagName === 'INPUT'"))
    options = frame.locator(_OPTION)

    def pressed(answers: list[tuple[str, str]], texts: list[str]) -> bool:
        choice = next((o for value, key in answers if (o := pick_option(texts, value, key))), None)
        if choice is not None:
            click_safely(options.nth(texts.index(choice)))
        return choice is not None

    click_safely(loc)  # a dropdown drawn as a plain <button> inside a form would submit it: left for you
    if pressed(says, _option_texts(options, 1000 if is_input else 2500)):  # before typing, which hides "Careers site" from "Company website"
        return
    for value, key in says:  # a box that you search in, or a long list that draws only some of its options
        if is_input:
            loc.fill(to_search_for(value, key), timeout=5000)
        else:
            type_text(frame.page, to_search_for(value, key)[:30])
        texts = _option_texts(options)
        if not texts and is_input:
            press_key(loc, "Enter")  # some list matches only after Enter (Workday's "How did you hear")
            texts = _option_texts(options)
        if pressed([(value, key)], texts):
            return
    press_key(loc, "Escape")
    if is_input:
        loc.fill("")
    raise LookupError(f"no option says {says[0][0]!r}")


def options_of(page, f: FieldInfo) -> list[str]:
    """What a list that the site draws itself offers: it's opened, read, and closed again. Closed without Escape where that will do: in a
    dialog, Escape can take the whole form away."""
    options = page.frames[f.frame].locator(_OPTION)
    loc = page.frames[f.frame].locator(f'[data-jt-idx="{f.idx}"]')
    try:
        click_safely(loc, timeout=2500)
        texts = _option_texts(options, 1500)
        for close in (lambda: loc.evaluate("el => el.blur()"), lambda: click_safely(loc, timeout=1500), lambda: press_key(loc, "Escape")):
            close()
            page.wait_for_timeout(150)
            if not options.count():
                break
        return texts
    except Exception:
        return []


def carry_out(page, plan: Plan) -> tuple[int, list[str]]:
    """Fill the fields as planned. Returns how many worked, and the questions of those that didn't."""
    filled, failed = 0, []
    for a in plan.actions:
        try:
            frame = page.frames[a.frame]
            loc = frame.locator(f'[data-jt-idx="{a.idx}"]')
            if a.op == "fill":
                if loc.get_attribute("type", timeout=5000) == "password":  # it has become one since it was read
                    raise LookupError("a password is yours to type")
                if loc.input_value(timeout=5000).strip():
                    raise LookupError("you've begun to type there")
                loc.fill(a.value, timeout=5000)
            elif a.op == "select":
                loc.select_option(label=a.value, timeout=5000)
            elif a.op == "check":
                loc.check(timeout=5000, force=True)
            elif a.op == "upload":
                loc.set_input_files(a.value, timeout=10000)
            elif a.op == "choose":
                choose(frame, loc, [(a.value, a.key), *a.others])
            filled += 1
        except Exception:
            failed.append(a.label)
    return filled, failed


# ------------------------------------------------------------------ the note at the bottom of the page
_BANNER_JS = r"""
(info) => {
  const old = document.getElementById('jt-banner'); if (old) old.remove();
  const d = document.createElement('div');
  d.id = 'jt-banner';
  d.style.cssText = 'position:fixed;z-index:2147483647;left:16px;right:16px;bottom:16px;background:#14161c;color:#fff;' +
    'padding:14px 40px 14px 18px;border-radius:12px;font:14px/1.45 system-ui,sans-serif;box-shadow:0 10px 30px rgba(0,0,0,.35);text-align:left';
  const line = (text, bold) => {
    const n = document.createElement('div');
    if (bold) n.style.fontWeight = '600'; else n.style.marginTop = '4px';
    n.textContent = text;
    d.appendChild(n);
  };
  line(info.title, true);
  if (info.note) line(info.note);
  if (info.needs.length) line('Needs your input (outlined in orange): ' + info.needs.join(' · '));
  const x = document.createElement('button');
  x.textContent = '×'; x.type = 'button';
  x.style.cssText = 'position:absolute;top:6px;right:10px;background:none;border:0;color:#fff;font-size:20px;cursor:pointer';
  x.onclick = () => d.remove();
  d.appendChild(x);
  document.body.appendChild(d);
}
"""
_OUTLINE_JS = """(els, [colour, grow]) => { for (const el of els) {
  el.style.outline = '3px solid ' + colour; el.style.outlineOffset = '2px';
  if (grow && el.tagName === 'TEXTAREA' && el.scrollHeight > el.clientHeight) el.style.height = el.scrollHeight + 6 + 'px';  // so that you can read it whole
} }"""
YOURS, THE_AIS = "#f59e0b", "#2563eb"  # orange, blue
Mark = tuple[int, str]  # a frame of the page, and which element in it


def _outline(page, marks: list[Mark], colour: str, grow: bool = False) -> None:
    for n in {frame for frame, _ in marks}:
        page.frames[n].locator(", ".join(m for frame, m in marks if frame == n)).evaluate_all(_OUTLINE_JS, [colour, grow])


def say(page, title: str, note: str = "", needs: list[str] | None = None, outline: list[Mark] | None = None, written: list[Mark] | None = None) -> None:
    """Leave a note at the bottom of the page, an orange line around what's meant, and a blue one around what the AI has `written`."""
    try:
        page.evaluate(_BANNER_JS, {"title": title, "note": note, "needs": (needs or [])[:12]})
        _outline(page, outline or [], YOURS)
        _outline(page, written or [], THE_AIS, grow=True)
    except Exception:
        pass  # the page went away, or takes no notes
