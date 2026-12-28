"""What a form still asks you, kept up to date while its window is open, and the answers that come for it, put in.

The helper leaves some fields to you. Here they're followed from look to look: one that you've filled in, or whose page you've left, isn't
open any more. Those that the AI may answer (drafts.py) are told to the app with their options. An answer comes back as a file: a long one that
the AI wrote, which you read right here in the form, or one that you've approved on the application's page. It goes in only where its question
still stands, empty, on a page that's known to be theirs. A draft that waits for you is never shown in the window: the site's scripts could
read it."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from . import drafts, handover, hands
from .page import FieldInfo
from .planner import option_group, plan_fill
from .questions import PLACEHOLDER_OPTION

IN = "in"  # what's said of an answer that is in the form
MOST_OPTIONS = 60  # a longer list is a list of countries or colleges, not a question for the AI
PATIENCE = 120.0  # seconds that the AI gets for a long answer. After that the window says that it's yours


@dataclass
class _Question:
    number: int
    page: int
    fields: set[tuple]  # what the fields of it look like: several for a choice
    label: str
    told: dict | None  # what the app is told of it, when the AI may answer it
    until: float = 0.0  # when the AI's answer should be here; 0 when none is coming by itself
    waits: bool = False  # there's one on the application's page, for you to read and put in
    missing: int = 0  # looks in a row that didn't find it


@dataclass
class Standing:
    """How a page stands, for the note in the window."""

    coming: int = 0  # answers that the AI is writing
    yours: list[str] = field(default_factory=list)  # the questions that are left to you
    marks: list[hands.Mark] = field(default_factory=list)  # and where on the page they are
    waiting: int = 0  # of what's yours, how many have an answer on the application's page
    written: int = 0  # answers of the AI's that you haven't approved
    written_marks: list[hands.Mark] = field(default_factory=list)
    in_one_line: bool = False  # one of them is in a box of one line, where you can't read it whole


def mark(f: FieldInfo) -> hands.Mark:
    return f.frame, f'[data-jt-idx="{f.idx}"]'


def is_empty(f: FieldInfo) -> bool:
    """Whether a field shows no answer: nothing, or a list's "Select One"."""
    return not f.value.strip() or (f.tag in ("listbox", "select") and bool(PLACEHOLDER_OPTION.match(f.value)))


class LeftToYou:
    def __init__(self, company: str | None, result: dict, save: Callable[[], None], sign: Callable[..., tuple], answers: str | None, writes: bool):
        """`answers`: what the name of each file with an answer begins with. `writes`: the AI writes the long ones by itself."""
        self.company, self.result, self.save, self.sign, self.writes = company, result, save, sign, writes
        self.answers = Path(answers) if answers else None
        self.questions: list[_Question] = []
        self.unread: list[tuple[int, set[tuple]]] = []  # the page and the fields of what the AI wrote by itself
        self.count = 0

    def _tell(self) -> None:
        self.result["needs_input"] = list(dict.fromkeys(q.label for q in self.questions))
        self.result["open"] = [] if self.result["ai_rule"] else [q.told | {"coming": q.until > 0} for q in self.questions if q.told]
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
            until = time.monotonic() + PATIENCE if told and self.writes and drafts.is_long(told["question"], told["options"]) else 0.0
            self.questions.append(_Question(self.count, id(page), {self.sign(page, x) for x in fields}, f.label, told, until))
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
        """Drop what's answered or gone, and put in what has come. Returns whether there's news of an answer."""
        shown = {self.sign(page, f): f for f in there}
        before, news = len(self.questions), False
        for q in [q for q in self.questions if q.page == id(page)]:
            now = [shown[s] for s in q.fields if s in shown]
            q.missing = 0 if now else q.missing + 1
            if q.missing > 1 or not all(is_empty(f) for f in now):
                self.questions.remove(q)
            elif now and q.told and (said := self._answer(q.number)) and said["question"] == q.told["question"]:
                self._take(page, q, now, said, sure)
                news = True
            elif 0 < q.until < time.monotonic():
                q.until, news = 0.0, True
        if news or len(self.questions) != before:
            self._tell()
        return news

    def only_on(self, pages: list) -> None:
        """What was asked in a tab that you've closed isn't asked any more. An answer that nothing on the page takes is accounted for, too."""
        there = {id(p) for p in pages}
        if any(q.page not in there for q in self.questions):
            self.questions = [q for q in self.questions if q.page in there]
            self._tell()
        for number in self._waiting() - {q.number for q in self.questions}:
            self._answer(number)
            self._say(number, "The form doesn't ask this any more.")

    def on(self, page, there: list[FieldInfo]) -> Standing:
        """How this page stands, of whose fields these are `there`."""
        shown = {self.sign(page, f): f for f in there}
        mine = [q for q in self.questions if q.page == id(page)]
        yours = [q for q in mine if not q.until]
        written = [shown[s] for at, fields in self.unread if at == id(page) for s in fields if s in shown]
        return Standing(len(mine) - len(yours), list(dict.fromkeys(q.label for q in yours)), [mark(shown[s]) for q in yours for s in q.fields if s in shown], sum(q.waits for q in yours),
                        len(written), [mark(f) for f in written], any(f.tag == "input" for f in written))

    # -------------------------------------------------------------- the answers that come
    def _waiting(self) -> set[int]:
        if self.answers is None:
            return set()
        names = (p.stem.removeprefix(self.answers.name) for p in self.answers.parent.glob(f"{self.answers.name}*.json"))
        return {int(n) for n in names if n.isdigit()}

    def _answer(self, number: int) -> dict | None:
        if self.answers is None:
            return None
        file = self.answers.with_name(f"{self.answers.name}{number}.json")
        said = handover.read(file)
        if said is not None:
            file.unlink(missing_ok=True)
        return said

    def _say(self, number: int, what: str) -> None:
        self.result["put_in"][str(number)] = what
        self.save()

    def _take(self, page, q: _Question, fields: list[FieldInfo], said: dict, sure: bool) -> None:
        q.until, q.waits = 0.0, bool(said.get("waits"))
        if not said["answer"]:
            return  # it's yours
        problem = self._put_in(page, q, fields, said["answer"], sure)
        if problem:
            q.waits = True  # the application's page has it, with the reason
            return self._say(q.number, problem)
        self.questions.remove(q)
        self.result["by_ai"].append(q.label)
        self.result["filled"] += 1
        if said["by_itself"]:
            self.unread.append((id(page), q.fields))
            self.result["written"].append({"question": said["question"], "answer": said["answer"], "quote": said["quote"]})
        self._say(q.number, IN)

    def _put_in(self, page, q: _Question, fields: list[FieldInfo], answer: str, sure: bool) -> str:
        """Returns why it didn't go in, or nothing."""
        if not sure:
            return "It isn't known any more whose page this is, so nothing was typed."
        if self.result["ai_rule"]:
            return "They have a rule about AI in applications, so nothing was typed."
        plan = plan_fill([FieldInfo(**{**f.__dict__, "value": ""}) for f in fields], {}, [{"question": q.label, "answer": answer}], None, None)
        filled, _ = hands.carry_out(page, plan)
        return "" if filled == 1 else "The form didn't take it. Copy it there yourself."
