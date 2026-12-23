"""What a text says about you that you never said: the numbers and names in a tailored resume that are in neither your
resume nor your facts. The AI is told not to add any, and this checks."""

import re

_NUMBER = re.compile(r"\d[\d,.]*\d|\d")
_MONTHS = set(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec"])
_NAME = re.compile(r"[A-Z][\w+#.]*[\w+#]|[a-z]+[A-Z]\w*")  # Kubernetes, C++, PyTorch, tensorFlow


def _numbers(text: str) -> list[str]:
    return [n.replace(",", "") for n in _NUMBER.findall(text)]


def _names(text: str) -> list[str]:
    """Names, without the word a line, a sentence, a label or a part after "|" starts with: "Built", "Tools:"."""
    found: list[str] = []
    for row in text.splitlines():
        if row == row.upper():
            continue  # a heading
        for part in re.split(r"(?<=[.!?])\s+|\s[|·]\s", re.sub(r"^\W*[\w /&+-]{1,30}:\s", ", ", row)):
            first = re.match(r"\W*", part)
            start = first.end() if first and not part.startswith(",") else 0
            found += [m[0] for m in _NAME.finditer(part) if m.start() != start or start == 0 and part.startswith(",")]
    return found


def _short(told: str) -> str:
    """What names of several words are shortened to: "IMC" for Internal Model Control."""
    return " ".join("".join(word[0] for word in run.split()) for run in re.findall(r"[A-Z][\w-]*(?:[ ][A-Z][\w-]*)+", told)).lower()


def unbacked(text: str, *sources: str) -> list[str]:
    """The numbers and names in a text that none of its sources has, each once, in the order they come."""
    told = " ".join(sources)
    numbers, words = set(_numbers(told)), {w.strip(".") for w in re.findall(r"[\w+#.]+", told.lower())}
    known, short = words | _MONTHS | {f"{w}s" for w in words}, _short(told)
    new = [n for n in _numbers(text) if n not in numbers]
    new += [n for n in _names(text) if n.lower() not in known and not (n.isupper() and n.lower() in short)]
    return list(dict.fromkeys(new))
