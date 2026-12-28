"""What's on a page: its opening words, its fields, and its links and buttons. Reading changes nothing on it but marks (data-jt-…)
that let hands.py find an element again."""

from dataclasses import dataclass
from typing import Any

from ..job_pages import host_of, takes_applications
from .planner import FieldInfo

_HELPERS = r"""
  const clean = t => (t || '').replace(/\s+/g, ' ').trim();
  const textOf = el => el ? clean(el.innerText || el.textContent) : '';
  const isVisible = el => {
    const st = window.getComputedStyle(el);
    return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length) && st.visibility !== 'hidden' && st.display !== 'none';
  };
  // All that match, in the page's order, also inside components that keep their parts to themselves (SmartRecruiters).
  const every = css => {
    const out = [];
    const walk = root => { for (const el of root.querySelectorAll('*')) {
      if (el.matches(css)) out.push(el);
      if (el.shadowRoot) walk(el.shadowRoot);
    } };
    walk(document);
    return out;
  };
  const up = (el, css) => {
    for (let at = el; at; at = at.getRootNode().host) { const hit = at.closest(css); if (hit) return hit; }
    return null;
  };
  const says = el => clean(textOf(el) || el.value || el.getAttribute('aria-label') || el.title);
"""

GIST_JS = r"""
() => {""" + _HELPERS + r"""
  const text = clean(document.body ? document.body.innerText : '');
  return {
    title: clean(document.title).slice(0, 200),
    headings: Array.from(document.querySelectorAll('h1, h2, [role="heading"]')).filter(isVisible).map(textOf).filter(Boolean).slice(0, 6)
      .map(t => t.slice(0, 200)),
    text: text.slice(0, 3000),
    length: text.length,
    frames: Array.from(document.querySelectorAll('iframe')).map(f => f.src).filter(Boolean).slice(0, 10),
  };
}
"""

# Without our own note, which lists the form's questions in one line: "Which AI tools do you use? · I confirm that this application is not…"
WORDS_JS = r"""
() => {
  const said = el => el ? el.innerText : '';
  const ours = said(document.getElementById('jt-banner'));
  return {at: location.href, all: [ours ? said(document.body).replace(ours, '') : said(document.body)]};
}
"""

FIELDS_JS = r"""
() => {""" + _HELPERS + r"""
  const out = [];
  // The form or dialog a field is in, in the words that say what it's for: its name, its headings and its buttons.
  const boxes = new Map();
  const boxOf = el => {
    const box = up(el, 'form, dialog, [role="dialog"], [aria-modal="true"]');
    if (!box) return {n: 0, words: ''};
    if (!boxes.has(box)) {
      const parts = css => Array.from(box.querySelectorAll(css));
      const lead = box.parentElement && textOf(box.parentElement).length < 600 ? textOf(box.parentElement).slice(0, 160) : '';
      boxes.set(box, {n: boxes.size + 1, words: clean([box.id, box.getAttribute('class'), box.getAttribute('name'), box.getAttribute('action'),
        box.getAttribute('role'), box.getAttribute('aria-label'), lead, ...parts('h1, h2, h3, h4, legend').slice(0, 4).map(textOf),
        ...parts('button, input[type="submit"], [role="button"]').slice(0, 8).map(says)].join(' ')).slice(0, 600)});
    }
    return boxes.get(box);
  };
  // A little of the text around a field that's in no form: "Get jobs like this by email".
  const around = el => {
    for (let at = el.parentElement, n = 0; at && n < 6; at = at.parentElement, n++) {
      const t = textOf(at);
      if (t.length > 25) return t.slice(0, 200);
    }
    return '';
  };
  // An upload button often says no more than "Upload from PC" (Phenom), or nothing (Workable): what it's for stands above it.
  const isResume = t => /\bresume\b|\br[ée]sum[ée]|\bcv\b|curriculum vitae/i.test(t);
  const forResume = el => {
    for (let at = el.parentElement || el.getRootNode().host, n = 0; at && n < 8; at = at.parentElement || at.getRootNode().host, n++) {
      const t = textOf(at);
      if (t.length > 500) return false;
      if (isResume(t)) return !/cover letter|transcript|photo|certificate|portfolio|passport/i.test(t);
    }
    return false;
  };
  // "Verify New Password *", not "How would you store passwords?".
  const isPassword = t => /^\W*(\S+ ){0,3}pass ?(word|code|phrase)( \S+){0,2}\W*$/i.test(t) && !t.includes('?');
  // What a list that you type into shows as chosen: beside the box, which is empty again (React Select).
  const chosenBeside = el => {
    for (let at = el.parentElement, n = 0; at && n < 6; at = at.parentElement, n++) {
      if (at.querySelectorAll('input:not([type="hidden"]):not([aria-hidden="true"]), select, textarea').length > 1) return '';
      const chosen = at.querySelector('[class*="single-value" i], [class*="singleValue" i], [class*="multi-value" i], [class*="multiValue" i], [data-automation-id="selectedItem"]');
      if (chosen) return textOf(chosen);
    }
    return '';
  };
  // Native fields, plus custom dropdowns: a button that opens a list (Workday) or a non-input combobox.
  let i = 0;
  for (const el of every('input, textarea, select, button[aria-haspopup="listbox"], [role="combobox"]:not(input):not(textarea)')) {
    if (up(el, '#jt-banner, [role="listbox"]')) continue;  // our banner; the options of an open list
    const root = el.getRootNode();
    const tag0 = el.tagName.toLowerCase();
    const listbox = !['input', 'textarea', 'select'].includes(tag0);
    const tag = listbox ? 'listbox' : tag0;
    let type = listbox ? 'listbox' :
      (el.getAttribute('type') || (tag === 'select' ? 'select' : tag === 'textarea' ? 'textarea' : 'text')).toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes(type)) continue;
    if (tag === 'input' && ['text', ''].includes(type) && (el.getAttribute('role') === 'combobox' ||
        ['list', 'both'].includes(el.getAttribute('aria-autocomplete')) || up(el, '[data-automation-id="multiSelectContainer"]')))
      type = 'combobox';  // you type, then pick from the list it shows
    if (!isVisible(el)) {
      // An upload box is mostly hidden behind a button of the site's own. One in a part of the page that's hidden isn't asked for yet.
      const parent = el.parentElement || root.host;
      if (type !== 'file' || ![parent, parent && parent.parentElement].some(p => p && isVisible(p))) continue;
    }
    if (el.disabled || el.getAttribute('aria-disabled') === 'true') continue;
    const typed = tag === 'textarea' || (tag === 'input' && !['file', 'checkbox', 'radio'].includes(type));
    if (typed && el.getBoundingClientRect().right + window.scrollX <= 0) continue;  // off the page: what you can't see, you can't check
    if (typed && el.getAttribute('aria-hidden') === 'true') continue;  // not for you: Greenhouse has one beside each list, for the browser to insist on
    let label = '';
    if (el.id) { const l = root.querySelector('label[for="' + CSS.escape(el.id) + '"]'); if (l) label = textOf(l); }
    if (!label && el.getAttribute('aria-labelledby')) label = el.getAttribute('aria-labelledby').split(/\s+/).map(id => textOf(root.getElementById(id))).join(' ');
    if (!label && !listbox) label = clean(el.getAttribute('aria-label'));
    const wrap = up(el, 'label');
    if (!label && wrap) label = textOf(wrap);
    const part = up(el, '.application-question, .field, .form-group, .form-field, .question, fieldset, li, [data-automation-id^="formField"]');
    let question = '';
    if (part) { const q = part.querySelector('legend, .application-label, label, .label, .text'); if (q) question = textOf(q); }
    if (!label && listbox) label = question || clean(el.getAttribute('aria-label'));
    const own = listbox ? textOf(el) : '';  // "Citizenship * Select an option": its name can have what it shows in it, which changes
    if (own && label !== own && label.endsWith(own)) label = clean(label.slice(0, -own.length));
    if (!label) label = question || clean(el.getAttribute('placeholder')) || clean(root.host && root.host.getAttribute('label'));
    // A password is yours alone and never read, also while the site shows it as plain text: it was seen as one before, or says so.
    if (tag === 'input' && type === 'text' && (el.hasAttribute('data-jt-secret') || isPassword(label) || /pass(word|code|phrase)/i.test(`${el.name} ${el.id}`)))
      type = 'password';
    if (type === 'password') {
      el.setAttribute('data-jt-secret', '');
      if (!/\p{L}/u.test(label)) label = 'Password';  // Siemens' says only "*"
    }
    if (type === 'file' && !isResume(`${label} ${el.name} ${el.id}`.replace(/_/g, ' ')) && forResume(el)) label = 'Resume';
    let optionLabel = '', group = null, options = [];
    if (type === 'radio' || type === 'checkbox') {
      optionLabel = label;
      group = el.name || null;
      const fs = up(el, 'fieldset');
      const legend = fs ? textOf(fs.querySelector('legend')) : '';
      label = legend || (question && question !== optionLabel ? question : label);
    }
    if (tag === 'select') options = Array.from(el.options).map(o => clean(o.text));
    el.setAttribute('data-jt-idx', String(i));
    const required = el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$/.test(label);
    let value;
    if (type === 'checkbox' || type === 'radio') value = el.checked ? 'checked' : '';
    else if (type === 'file') value = el.files.length ? 'attached' : '';
    else if (type === 'password') value = el.value ? 'set' : '';
    else if (listbox) value = own;  // the chosen option's text, or a placeholder such as "Select One"
    else if (tag === 'select') value = el.value && el.selectedOptions.length ? clean(el.selectedOptions[0].text) : '';  // the same
    else value = el.value || (type === 'combobox' ? chosenBeside(el) : '');
    const box = boxOf(el);
    out.push({idx: i, tag, type, name: el.name || '', id: el.id || '', label: label.slice(0, 300), required, options, group, option_label: optionLabel,
              value, box: box.n, place: box.n ? box.words : around(el), hint: clean(el.getAttribute('placeholder')).slice(0, 100),
              most: el.maxLength > 0 ? el.maxLength : 0});
    i++;
  }
  return {at: location.href, all: out};
}
"""

CLICKS_JS = r"""
() => {""" + _HELPERS + r"""
  const out = [];
  let i = 0;
  for (const el of every('a[href], button, [role="button"], [role="link"], input[type="submit"], input[type="button"]')) {
    if (i >= 800) break;
    if (up(el, '#jt-banner')) continue;
    const text = says(el).slice(0, 200);
    const url = el.tagName === 'A' && /^https?:/.test(el.href) ? el.href : '';
    if (!text && !url) continue;
    const block = up(el, 'tr, li, p, dd') || el.parentElement;
    const line = textOf(block), at = text ? line.indexOf(text) : -1;
    // The heading of the smallest part of the page that has one: the job's own title, or another job's in a list of them.
    let heading = '';
    for (let part = el.parentElement, n = 0; part && n < 8 && !heading; part = part.parentElement || part.getRootNode().host, n++) {
      const h = part.querySelector && part.querySelector('h1, h2, h3, h4, [role="heading"]');
      if (h && !el.contains(h)) heading = textOf(h).slice(0, 200);
    }
    const place = up(el, 'nav, [role="navigation"], header, footer');
    el.setAttribute('data-jt-way', String(i));
    out.push({idx: i, text, url, heading, near: at > 0 ? line.slice(Math.max(0, at - 80), at) : '', link: el.tagName === 'A' && !!url,
      hint: clean([el.getAttribute('aria-label'), el.title].join(' ')).slice(0, 200), look: clean(el.getAttribute('class')).slice(0, 300),
      visible: isVisible(el), menu: ['menu', 'true'].includes(el.getAttribute('aria-haspopup')) || !!up(el, '[role="menu"], [role="menubar"]'),
      frame_part: place ? place.tagName.toLowerCase() : ''});
    i++;
  }
  return {at: location.href, all: out};
}
"""


@dataclass(frozen=True)
class Gist:
    """What a page is, at a glance."""

    title: str = ""
    headings: tuple[str, ...] = ()
    text: str = ""  # its first 3,000 characters
    length: int = 0  # and how much there is in all
    frames: tuple[str, ...] = ()  # the addresses of the frames in it

    @property
    def top(self) -> str:
        return " ".join((self.title, *self.headings))


@dataclass(frozen=True)
class Click:
    """A link or a button."""

    frame: int
    idx: int
    text: str
    url: str = ""  # where a link goes; "" for a button
    heading: str = ""  # of the part of the page it's in
    near: str = ""  # the words just before it
    hint: str = ""  # what it says to a screen reader, or when pointed at
    look: str = ""  # its style: the buttons of a list all have the same
    link: bool = False
    visible: bool = True
    menu: bool = False
    frame_part: str = ""  # nav, header or footer


def _read(page, script: str, company: str | None) -> list[tuple[int, Any]]:
    """What a script finds in the page and in the frames that are its own or take its applications (Greenhouse's form, iCIMS). Not in
    the rest, which are adverts. The address comes with the answer: a frame that's blank one moment can be an advert's the next."""
    def ours(at: str) -> bool:
        return at in ("", "about:blank", "about:srcdoc") or host_of(at) == host_of(page.url) or takes_applications(at, company)

    out = []
    for n, frame in enumerate(page.frames):
        if n and not ours(frame.url):
            continue
        try:
            found = frame.evaluate(script)
        except Exception:
            continue  # it went away, or can't be read
        if not n or ours(found["at"]):
            out += [(n, one) for one in found["all"]]
    return out


def words(page, company: str | None) -> str:
    """All that's written on a page, and in the frames that are its own."""
    return "\n".join(text for _, text in _read(page, WORDS_JS, company))


def gist(page) -> Gist:
    raw = page.evaluate(GIST_JS)
    return Gist(**{**raw, "headings": tuple(raw["headings"]), "frames": tuple(raw["frames"])})


def fields(page, company: str | None = None) -> list[FieldInfo]:
    return [FieldInfo(frame=n, **f) for n, f in _read(page, FIELDS_JS, company)]


def clicks(page, company: str | None = None) -> list[Click]:
    return [Click(frame=n, **c) for n, c in _read(page, CLICKS_JS, company)]
