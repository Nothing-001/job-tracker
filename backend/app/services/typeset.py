"""A resume's text as a one-page PDF, made by the browser that's already installed: nothing else to set up.

The text is laid out like any plain resume: the name on the first line and how to reach you under it, headings in capitals
(or Markdown's ##), a line per job or project that ends with its dates in brackets, and bullets. The page is plain on
purpose: one column of real text in reading order, because application systems read the text, not the picture.
"""

import re
from html import escape

from .. import browser
from ..errors import Invalid, NoAnswer

WIDTH, HEIGHT = 695, 1035  # what A4 leaves inside the margins below, in the browser's pixels (96 to the inch)
MOST, LEAST = 10.8, 8.6  # the text is as large as one page allows, between these sizes (points)
CSS = """
@page { size: A4; margin: 11mm 13mm }
* { margin: 0; padding: 0; box-sizing: border-box }
body { font: 10pt/1.32 Calibri, Carlito, "Segoe UI", Arial, sans-serif; font-variant-ligatures: none; color: #111 }
h1 { font-size: 1.95em; line-height: 1.15; text-align: center }
.reach { text-align: center; font-size: .96em }
h2 { font-size: 1.03em; letter-spacing: .05em; border-bottom: .7pt solid #555; margin: .7em 0 .25em; break-after: avoid }
h3 { font-size: 1em; display: flex; justify-content: space-between; gap: 1em; margin-top: .35em; break-after: avoid }
time { font-weight: 400; white-space: nowrap }
ul { padding-left: 1.2em }
li, p { margin-top: .12em; break-inside: avoid }
a { color: inherit; text-decoration: none }
"""
FIT = """([most, least, height]) => {
  for (let pt = most; pt >= least; pt -= 0.1) {
    document.body.style.fontSize = pt + 'pt'
    if (document.body.getBoundingClientRect().height <= height) return
  }
  document.body.style.fontSize = '9.8pt'  // too long for one page at any readable size: a comfortable one, on two
}"""

_BULLET = re.compile(r"^\s*[-*•–]\s+(.+)$")
_DATED = re.compile(r"^(.+?)\s*[(\[]([^()\[\]]*\b(?:19|20)\d\d\b[^()\[\]]*)[)\]]\s*$")  # "Intern, Acme (May 2026 - Jul 2026)"
_LABEL = re.compile(r"^([^\W\d_][\w /&+()-]{1,45}:)(?=\s)")  # "Languages: C++, Java", "Statistics (coursework): PCA"
_LINK = re.compile(r"https?://(?:www\.)?([^\s|,]+?)/?(?=[\s|,]|$)|([\w.+-]+@[\w-]+(?:\.[\w-]+)+)")


def _heading(row: str) -> str | None:
    if row.startswith("#"):
        return row.lstrip("# ").strip("* ")
    letters = [c for c in row if c.isalpha()]
    return row if len(letters) > 3 and row == row.upper() and len(row) <= 45 and "," not in row else None


def _unwrapped(rows: list[str]) -> list[str]:
    """The lines of a text, with one that was broken to fit a width put together again: the rest of a bullet or a list."""
    out: list[str] = []
    for row in rows:
        before = out[-1] if out else ""
        own = _BULLET.match(row) or _heading(row) or _LABEL.match(row) or _DATED.match(row)
        broken = before and row and not own and not _heading(before) and not _DATED.match(before) and (
            not row[0].isupper() or before.endswith(",") or before.split()[-1] in ("a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"))
        if broken:
            out[-1] = f"{before} {row}"
        else:
            out.append(row)
    return out


def _inline(text: str) -> str:
    linked = _LINK.sub(lambda m: f'<a href="mailto:{m[2]}">{m[2]}</a>' if m[2] else f'<a href="{m[0]}">{m[1]}</a>', escape(text, quote=False))
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", linked)


def html_of(text: str) -> str:
    """The resume as a page. Everything in it is escaped, and it loads nothing."""
    rows = [row.strip() for row in text.strip().splitlines()]
    name, rest = (rows[0].strip("#* "), rows[1:]) if rows else ("", [])
    top = 0
    while top < len(rest) and rest[top] and not _heading(rest[top]):
        top += 1
    out = [f"<h1>{escape(name.title() if name.isupper() else name)}</h1>", *(f'<p class="reach">{_inline(x)}</p>' for x in rest[:top])]
    body = [row for row in _unwrapped(rest[top:]) if row]
    in_list = False
    for row, after in zip(body, [*body, ""][1:], strict=True):
        bullet, heading, label = _BULLET.match(row), _heading(row), _LABEL.match(row)
        dated = None if label else _DATED.match(row)  # "School: Class X (2021)" is a line of text
        if in_list != bool(bullet):
            out.append("<ul>" if bullet else "</ul>")
            in_list = bool(bullet)
        if bullet:
            out.append(f"<li>{_inline(bullet[1])}</li>")
        elif heading:
            out.append(f"<h2>{escape(heading.upper())}</h2>")
        elif dated:
            out.append(f"<h3><span>{_inline(dated[1])}</span><time>{escape(dated[2].replace(' - ', ' – '))}</time></h3>")
        elif _BULLET.match(after) and not label:
            out.append(f"<h3>{_inline(row)}</h3>")
        else:
            out.append(f"<p>{_LABEL.sub(r'<b>\1</b>', _inline(row))}</p>")
    title = escape(f"{name.title()} Resume")
    return f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{title}</title><style>{CSS}</style><body>{''.join(out)}{'</ul>' if in_list else ''}</body></html>"


def typeset(text: str) -> bytes:
    if not browser.installed():
        raise Invalid("Making a PDF needs Playwright: run  .venv\\Scripts\\python -m pip install playwright. Or upload a PDF of your own.")
    from playwright.sync_api import Error, sync_playwright  # imported when it's needed: it takes a moment

    at = browser.executable()
    which: dict = {"executable_path": at} if at else {"channel": browser.channel()}
    try:
        with sync_playwright() as p, p.chromium.launch(headless=True, **which) as b:
            page = b.new_page(viewport={"width": WIDTH, "height": HEIGHT})
            page.set_content(html_of(text))
            page.evaluate(FIT, [MOST, LEAST, HEIGHT])
            return page.pdf(prefer_css_page_size=True, print_background=True, tagged=True)
    except Error as e:
        raise NoAnswer(f"The browser couldn't make the PDF: {str(e).splitlines()[0][:200]}") from e
