"""robots.txt rules (RFC 9309): which paths a site lets automated tools read, and how fast.

Only parsing and matching live here; fetching, caching and pacing are in sources.py.
"""

import re
from dataclasses import dataclass, field

MAX_BYTES = 512 * 1024  # RFC 9309 asks parsers to read at least 500 KiB


@dataclass
class Rules:
    """The rules of the group that applies to us. No rules means everything is allowed."""

    rules: list[tuple[bool, str]] = field(default_factory=list)  # (allow, path pattern)
    crawl_delay: float | None = None

    def allowed(self, path: str, ignore_case: bool = False) -> bool:
        """`path` is the URL path plus '?query'. The longest matching pattern wins; on a tie, allow wins."""
        if path in ("/robots.txt", ""):
            return True
        target = path.lower() if ignore_case else path
        best: tuple[int, bool] | None = None
        for allow, pattern in self.rules:
            if not _compile(pattern.lower() if ignore_case else pattern).match(target):
                continue
            score = (len(pattern), allow)
            if best is None or score > best:
                best = score
        return True if best is None else best[1]

    def paths(self) -> list[str]:
        return [p for _, p in self.rules]


ALLOW_ALL = Rules()


_cache: dict[str, re.Pattern] = {}


def _compile(pattern: str) -> re.Pattern:
    rx = _cache.get(pattern)
    if rx is None:
        anchored = pattern.endswith("$")
        body = pattern[:-1] if anchored else pattern
        rx = re.compile("".join(".*" if ch == "*" else re.escape(ch) for ch in body) + ("$" if anchored else ""))
        if len(_cache) < 4096:
            _cache[pattern] = rx
    return rx


def _token(agent: str) -> str:
    """'JobTracker/1.0 (personal job-search tool)' -> 'jobtracker' (robots.txt names products, not versions)."""
    return re.split(r"[/\s]", agent.strip().lower(), maxsplit=1)[0]


def parse(text: str, agent: str) -> Rules:
    """Pick the group for `agent` (a product token such as 'JobTracker'), falling back to the '*' group.

    Several groups naming the same agent are merged, as the RFC asks. Unknown lines are ignored.
    """
    agent = _token(agent)
    groups: list[tuple[set[str], list[tuple[bool, str]], list[float]]] = []
    agents: set[str] = set()
    rules: list[tuple[bool, str]] = []
    delays: list[float] = []
    in_rules = False

    def close() -> None:
        if agents:
            groups.append((set(agents), list(rules), list(delays)))

    for raw in text[:MAX_BYTES].splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        key, value = (s.strip() for s in line.split(":", 1))
        key = key.lower()
        if key == "user-agent":
            if in_rules:  # a user-agent line after rules starts a new group
                close()
                agents, rules, delays, in_rules = set(), [], [], False
            agents.add(_token(value))
        elif key in ("allow", "disallow"):
            in_rules = True
            if value:  # "Disallow:" with nothing after it allows everything, so it adds no rule
                rules.append((key == "allow", value if value.startswith(("/", "*")) else "/" + value))
        elif key == "crawl-delay":
            in_rules = True
            try:
                delays.append(max(0.0, float(value)))
            except ValueError:
                pass
    close()

    def merge(names: set[str]) -> Rules | None:
        picked = [g for g in groups if g[0] & names]
        if not picked:
            return None
        merged = Rules([r for g in picked for r in g[1]])
        found = [d for g in picked for d in g[2]]
        merged.crawl_delay = max(found) if found else None
        return merged

    return merge({agent}) or merge({"*"}) or Rules()
