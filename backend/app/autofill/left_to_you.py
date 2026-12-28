"""What a form still asks you, kept up to date while its window is open, and the answers that you've approved, put in.

The helper leaves some fields to you. Here they're followed from look to look: one that you've filled in, or whose page you've left, isn't
open any more. Those that the AI may draft an answer to (drafts.py) are told to the app with their options. A draft is shown and approved
there, never in the window, where the site's own scripts could read it. Your approval comes as a file, one for each answer, and it goes in only
where the question still stands, empty, on a page that's known to be theirs."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import drafts, hands
from .page import FieldInfo
from .planner import option_group, plan_fill
from .questions import PLACEHOLDER_OPTION

IN = "in"  # what's said of an approved answer that is in the form
MOST_OPTIONS = 60  # a longer list is a list of countries or colleges, not a question for a draft


@dataclass
class _Question:
    number: int
    page: int
    fields: set[tuple]  # what the fields of it look like: several for a choice
    label: str
    told: dict | None  # what the app is told of it, when a draft could answer it
    missing: int = 0  # looks in a row that didn't find it


def is_empty(f: FieldInfo) -> bool:
    """Whether a field shows no answer: nothing, or a list's "Select One"."""
    return not f.value.strip() or (f.tag in ("listbox", "select") and bool(PLACEHOLDER_OPTION.match(f.value)))


class LeftToYou:
    def __init__(self, company: str | None, result: dict, save: Callable[[], None], sign: Callable[..., tuple], approved: str | None):
        self.company, self.result, self.save, self.sign = company, result, save, sign
        self.approved = Path(approved) if approved else None  # what the name of each approval begins with
        self.questions: list[_Question] = []
        self.count = 0

    def _tell(self) -> None:
        self.result["needs_input"] = list(dict.fromkeys(q.label for q in self.questions))
        self.result["open"] = [] if self.result["ai_rule"] else [q.told for q in self.questions if q.told]
        self.save()

    # -------------------------------------------------------------- what's left to you
    def add(self, page, left: list[FieldInfo], there: list[FieldInfo]) -> None:
        """Follow the fields that the helper has just left to you, of all that are `there`."""
        for f in left:
            group = option_group(f)
            fields = [x for x in there if group and option_group(x) == group] or [f]
            self.count += 1
            told = None
            if not self.result["ai_rule"] and (group or f.type not in ("password", "file", "checkbox")) and drafts.may_be_drafted(f.label, self.company):
                told = self._as_told(page, f, fields if group else [])
            self.questions.append(_Question(self.count, id(page), {self.sign(page, x) for x in fields}, f.label, told))
        self._tell()

    def _as_told(self, page, f: FieldInfo, group: list[FieldInfo]) -> dict | None:
        options = [x.option_label for x in group] or [o for o in f.options if o and not PLACEHOLDER_OPTION.match(o)]
        if f.tag == "listbox" or f.type == "combobox":
            options = hands.options_of(page, f)
            if not options:
                return None  # nobody knows what it takes
        if len(options) > MOST_OPTIONS:
            return None
        return {"id": self.count, "question": f.label.strip(" *"), "options": options, "long": f.tag == "textarea", "most": f.most}

    # -------------------------------------------------------------- from look to look
    def look(self, page, there: list[FieldInfo], sure: bool) -> bool:
        """Drop what's answered or gone, and put in what you've approved. Returns whether something went in."""
        shown = {self.sign(page, f): f for f in there}
        before, went_in = len(self.questions), False
        for q in [q for q in self.questions if q.page == id(page)]:
            now = [shown[s] for s in q.fields if s in shown]
            q.missing = 0 if now else q.missing + 1
            if q.missing > 1 or not all(is_empty(f) for f in now):
                self.questions.remove(q)
            elif now and (answer := self._approval(q.number)) is not None:
                went_in = self._put_in(page, q, now, answer, sure) or went_in
        if len(self.questions) != before:
            self._tell()
        return went_in

    def only_on(self, pages: list) -> None:
        """What was asked in a tab that you've closed isn't asked any more. An approval that nothing on the page takes is answered, too."""
        there = {id(p) for p in pages}
        if any(q.page not in there for q in self.questions):
            self.questions = [q for q in self.questions if q.page in there]
            self._tell()
        for number in self._waiting() - {q.number for q in self.questions}:
            self._approval(number)
            self._say(number, "The form doesn't ask this any more.")

    # -------------------------------------------------------------- what you've approved
    def _waiting(self) -> set[int]:
        if self.approved is None:
            return set()
        names = (p.stem.removeprefix(self.approved.name) for p in self.approved.parent.glob(f"{self.approved.name}*.json"))
        return {int(n) for n in names if n.isdigit()}

    def _approval(self, number: int) -> str | None:
        if self.approved is None:
            return None
        file = self.approved.with_name(f"{self.approved.name}{number}.json")
        try:
            answer = json.loads(file.read_text(encoding="utf-8"))["answer"]
        except (OSError, ValueError, LookupError):
            return None
        file.unlink(missing_ok=True)
        return answer

    def _say(self, number: int, what: str) -> None:
        self.result["put_in"][str(number)] = what
        self.save()

    def _put_in(self, page, q: _Question, fields: list[FieldInfo], answer: str, sure: bool) -> bool:
        if not sure:
            self._say(q.number, "It isn't known any more whose page this is, so nothing was typed.")
            return False
        if self.result["ai_rule"]:
            self._say(q.number, "They have a rule about AI in applications, so nothing was typed.")
            return False
        plan = plan_fill([FieldInfo(**{**f.__dict__, "value": ""}) for f in fields], {}, [{"question": q.label, "answer": answer}], None, None)
        filled, _ = hands.carry_out(page, plan)
        if filled != 1:
            self._say(q.number, "The form didn't take it. Copy it there yourself.")
            return False
        self.questions.remove(q)
        self.result["by_ai"].append(q.label)
        self.result["filled"] += 1
        self._say(q.number, IN)
        return True
