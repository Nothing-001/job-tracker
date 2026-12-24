"""What a text says about you that you never said. The AI is told to keep to your resume and your facts, and this checks: the
numbers and names by rule (`unbacked`), and in what a free backup wrote, every statement (`only_true`)."""

import logging
import re

from pydantic import ValidationInfo, field_validator

from .. import ai_models as M
from .. import prompts as P
from ..llm import LLM, MAIN_PROVIDERS, LLMError

log = logging.getLogger("uvicorn.error")

WHOLE = 0.6  # a checked text shorter than this part of the original came back cut off, not corrected
_SAME = str.maketrans({**dict.fromkeys("‐‑‒–—", "-"), **dict.fromkeys("‘’", "'"), **dict.fromkeys("“”", '"')})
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


def _times(claim: str, text: str) -> int:
    """How often a text has these words, whatever dashes, quotation marks and spaces they were copied with."""
    words, among = (" ".join(x.translate(_SAME).lower().split()) for x in (claim, text))
    return among.count(words.strip(" .\"'")) if words.strip(" .\"'") else 0


def _corrected(text: str) -> type[M.CheckedOut]:
    """The shape of a check of this text. An answer that leaves in a claim it names is refused, so the next provider is asked:
    gpt-oss named six in a resume and gave it back unchanged. So is one that comes back cut off."""

    class Corrected(M.CheckedOut):
        @field_validator("text")
        @classmethod
        def without_them(cls, new: str, info: ValidationInfo) -> str:
            if len(new) < WHOLE * len(text) or any(0 < _times(c, text) <= _times(c, new) for c in info.data.get("unsupported", [])):
                raise ValueError("not corrected")
            return new

    return Corrected


def only_true(llm: LLM, by: str, text: str, who: str, job: str = "") -> tuple[str, list[str] | None]:
    """A text without what your facts don't say, and the claims that were taken out (None: nobody could check it). Claude keeps
    to the facts. The free backups like to add what would suit the job ("risk-focused summaries for business partners"), with
    no new number or name to catch it by, so the one that judges jobs reads the text again against the facts. In two resumes,
    a letter and an answer (24 Dec 2026) that took out every invented duty, and next to nothing true."""
    if by in MAIN_PROVIDERS or not text.strip():
        return text, []
    try:
        checked = llm.ask(P.BASE_SYSTEM, P.check_prompt(who, text, job), _corrected(text), "check")
    except LLMError as e:
        log.warning("Couldn't check a text against your facts: %s", e)
        return text, None
    return checked.text, [c for c in checked.unsupported if _times(c, text)]


def unbacked(text: str, *sources: str) -> list[str]:
    """The numbers and names in a text that none of its sources has, each once, in the order they come."""
    told = " ".join(sources)
    numbers, words = set(_numbers(told)), {w.strip(".") for w in re.findall(r"[\w+#.]+", told.lower())}
    known, short = words | _MONTHS | {f"{w}s" for w in words}, _short(told)
    new = [n for n in _numbers(text) if n not in numbers]
    new += [n for n in _names(text) if n.lower() not in known and not (n.isupper() and n.lower() in short)]
    return list(dict.fromkeys(new))
