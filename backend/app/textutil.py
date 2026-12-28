"""Text helpers: HTML to text, tokenising, and name normalisation used for matching."""

import html as htmllib
import re
import sys
from datetime import UTC, datetime
from html.parser import HTMLParser

_BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "ul", "ol", "table"}
_SKIP = {"script", "style", "noscript", "svg", "head", "template"}


class _Extractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skip += 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP and self._skip:
            self._skip -= 1
        elif tag in _BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def console_safe() -> None:
    """Let a command-line tool print any text from the outside world. On Windows, output sent to a file or a pipe uses
    a legacy code page (cp1252), and one character it lacks (a zero-width space in a job title) raises
    UnicodeEncodeError and ends the run. Such a character prints as "?" instead; the encoding is kept as it was."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            reconfigure(errors="replace")


def html_to_text(html: str | None) -> str:
    """The visible text, with paragraph breaks."""
    if not html:
        return ""
    p = _Extractor()
    try:
        p.feed(html)
        p.close()
    except Exception:  # malformed markup: fall back to a crude strip
        return re.sub(r"<[^>]+>", " ", html)
    text = "".join(p.parts)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n\s*(\n\s*)+", "\n\n", text)
    return text.strip()


class _AnchorExtractor(HTMLParser):
    """Links with their visible text, the text right after them (job-alert emails put company and city there) and the text
    right before them (a job blog says "Apply Link:" there)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.anchors: list[list[str]] = []  # [href, text, following text, text before]
        self._open: list[str] | None = None
        self._before = ""
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self._skip += 1
        elif tag == "a":
            href = dict(attrs).get("href") or ""
            self._open = [href, "", "", " ".join(self._before.split())[-80:]] if href.startswith(("http://", "https://")) else None
            if self._open:
                self.anchors.append(self._open)
        elif tag in _BLOCK:
            self._new_line()

    def handle_endtag(self, tag):
        if tag in _SKIP and self._skip:
            self._skip -= 1
        elif tag == "a":
            self._open = None
        elif tag in _BLOCK:
            self._new_line()

    def _new_line(self) -> None:
        """What comes next is on a line of its own, in a link as well as after one."""
        if self._open is not None:
            self._open[1] += "\n"
        elif self.anchors and len(self.anchors[-1][2]) < 300:
            self.anchors[-1][2] += "\n"

    def handle_data(self, data):
        if self._skip:
            return
        self._before = (self._before + data)[-300:]
        if self._open is not None:
            self._open[1] += re.sub(r"\s+", " ", data)  # where the HTML itself breaks a line, the page doesn't
        elif self.anchors and len(self.anchors[-1][2]) < 300:
            self.anchors[-1][2] += data


def _anchors(html: str | None) -> list[list[str]]:
    p = _AnchorExtractor()
    try:
        p.feed(html or "")
        p.close()
    except Exception:
        return []
    return p.anchors


def html_anchors(html: str | None) -> list[tuple[str, str, str]]:
    """(href, link text, text that follows the link) for each http(s) link, in document order, both with their lines."""
    def lines(s: str) -> str:
        return "\n".join(line for ln in s.splitlines() if (line := " ".join(ln.split())))
    return [(href, lines(text), lines(tail)) for href, text, tail, _ in _anchors(html)]


def html_links(html: str | None) -> list[tuple[str, str, str]]:
    """(href, link text, the words before the link) for each http(s) link, in document order. The text has no lines: what stands in
    two blocks of a link runs on, which the rules that read it were measured with (job_pages.way_to_posting)."""
    return [(href, " ".join(text.replace("\n", "").split()), before) for href, text, _, before in _anchors(html)]


def strip_tags(s: str | None) -> str:
    return htmllib.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


_TOKEN = re.compile(r"[a-z][a-z0-9+#]*(?:\.[a-z0-9]+)*[+#]*")
STOPWORDS = set(
    ["a", "about", "above", "after", "again", "all", "also", "am", "an", "and", "any", "are", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but", "by", "can", "could", "did", "do", "does", "doing", "down", "during", "each", "few", "for", "from", "further", "had", "has", "have", "having", "he", "her", "here", "hers", "him", "his", "how", "i", "if", "in", "into", "is", "it", "its", "itself", "just", "me", "more", "most", "my", "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or", "other", "our", "out", "over", "own", "same", "she", "should", "so", "some", "such", "than", "that", "the", "their", "them", "then", "there", "these", "they", "this", "those", "through", "to", "too", "under", "until", "up", "very", "was", "we", "were", "what", "when", "where", "which", "while", "who", "whom", "why", "will", "with", "would", "you", "your", "yours", "able", "ability", "across", "work", "working", "works", "team", "teams", "strong", "good", "great", "excellent", "skills", "skill", "knowledge", "experience", "experienced", "years", "year", "role", "roles", "job", "jobs", "candidate", "candidates", "company", "opportunity", "responsibilities", "requirements", "required", "preferred", "plus", "etc", "including", "within", "well", "new", "using", "use", "used", "help", "ensure", "across", "must", "like", "looking", "join", "apply", "people", "based", "world", "best", "one", "two", "three", "day", "days", "time", "full", "part"]
)


def tokens(text: str | None) -> list[str]:
    return [t for t in _TOKEN.findall((text or "").lower()) if t not in STOPWORDS and len(t) > 1]


_COMPANY_SUFFIX = re.compile(
    r"\b(inc|llc|ltd|limited|pvt|private|corp|corporation|co|plc|gmbh|technologies|technology|india|global|"
    r"careers?|recruit(?:ing|ment)|talent|acquisition|team|hr|jobs|hiring|group|the)\b"
)


def norm_company(name: str | None) -> str:
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    s = _COMPANY_SUFFIX.sub(" ", s)
    return " ".join(s.split())


def norm_text(s: str | None) -> str:
    return " ".join(re.sub(r"[^a-z0-9+# ]+", " ", (s or "").lower()).split())


def parse_iso(value: str | int | float | None) -> datetime | None:
    """Parse an ISO 8601 string (or epoch ms) to a naive datetime; None if it can't be parsed."""
    if value in (None, ""):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=UTC).replace(tzinfo=None)
        v = str(value).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(v)
        return dt.replace(tzinfo=None) if dt.tzinfo is None else dt.astimezone(UTC).replace(tzinfo=None)
    except (ValueError, OverflowError, OSError):
        return None
