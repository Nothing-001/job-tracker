"""Decide how to fill a form from the applicant profile. Pure functions: no browser needed, easy to test.

Rules:
- A field is filled only from an explicit profile value or a saved answer whose question matches. Nothing is guessed.
- What a form asks about you as a person (gender, date of birth, disability, marital status...) is filled only where the form insists on it,
  and only with your detail for it or an answer you saved for that very question.
- ID numbers (Aadhaar, PAN, passport...), codes that a site sends you, consent / terms checkboxes and passwords are always yours.
- Yes/no questions are answered only when the corresponding profile flag is set.
- Fields that already contain something are left alone.
- A box that says it's to be left empty is ("This input is for robots only").
"""

import re
from dataclasses import dataclass, field

from .questions import (
    ABROAD,
    ONLY_WHERE_IT_INSISTS,
    PERSONAL_KEYS,
    WHERE_YOU_MAY_WORK,
    YES_NO_KEYS,
    about_a_skill,
    asks_you,
    classify,
    date_as,
    match_answer,
    pick_option,
)

ADDRESS = ("street", "city", "state", "postal_code", "country")
_A_JOB = ("current_title", "current_company")
A_LOT_TO_READ = 120  # letters: past that a label says something, and a box under it isn't there for a detail of yours
# "Leave this field blank", but not "LinkedIn URL (leave blank if you don't have one)".
_LEAVE_EMPTY = re.compile(r"\brobots? only\b|\bif you(?:'|’)?(?:re| are) (?:a )?human\b"
                          r"|^(?!.*\b(?:if|unless|when)\b).*\b(?:leave|keep) (?:(?:this|the) )?(?:field |box |input )?(?:blank|empty)\b", re.I)
# A line of your CV: "Job title, Company, Location, From, To". That location is the employer's or the school's, not where you live.
_CV_LINE = re.compile(r"^\W*(?:(?:job )?title|position|company|employer|organi[sz]ation|school|college|university|institution|degree|major|field of study)\W*$", re.I)
_LOCATION = re.compile(r"^\W*location\W*$", re.I)
_SAYS_NOT = re.compile(r"\b(?:not|never|no)\b|n['’]t\b", re.I)
_A_CITY = re.compile(r"^\W*(?:city|town)\b", re.I)
_SINCE_WHEN = re.compile(r"^\W*(?:from|to|start|end)\b|\b(?:start|end)\s*(?:date|month|year)\b", re.I)


@dataclass
class FieldInfo:
    frame: int
    idx: int
    tag: str  # input | textarea | select | listbox (a button that opens a list of options, as on Workday)
    type: str  # the input type; "combobox" for a box you type in to pick from a list (React Select and the like)
    name: str = ""
    id: str = ""
    label: str = ""
    required: bool = False
    options: list[str] = field(default_factory=list)
    group: str | None = None
    option_label: str = ""
    value: str = ""
    box: int = 0  # the form or dialog it's in, numbered as they come; 0 when it's in none
    place: str = ""  # what that calls itself ("Subscribe to our newsletter"), or the text around a field that's in none
    hint: str = ""  # what stands in an empty box ("DD/MM/YYYY")
    most: int = 0  # characters that it takes; 0 when it doesn't say


@dataclass
class Action:
    frame: int
    idx: int
    op: str  # fill | select | check | upload | choose (open a custom list, pick the matching option)
    value: str
    key: str  # the detail it is; "answer" for one that you saved, "ai_answer" for one that the AI wrote
    label: str
    others: list[tuple[str, str]] = field(default_factory=list)  # what else would do, and whose it is, where the options show only once it's open


@dataclass
class Plan:
    actions: list[Action] = field(default_factory=list)
    needs_input: list[str] = field(default_factory=list)
    left: list[FieldInfo] = field(default_factory=list)  # the fields of those questions
    sensitive: list[str] = field(default_factory=list)


def _is_a_list(f: FieldInfo) -> bool:
    return f.tag in ("select", "listbox") or f.type in ("radio", "combobox")


def option_group(f: FieldInfo) -> tuple[int, str] | None:
    """The group of options that a field is one of: radio buttons, or two boxes that say Yes and No."""
    if f.type == "radio":
        return f.frame, f.group or f"#{f.idx}"
    two_boxes = f.type == "checkbox" and f.option_label != f.label and f.option_label.strip().lower() in ("yes", "no")
    return (f.frame, f"= {f.label}") if two_boxes else None


def profile_value(key: str, profile: dict) -> str | None:
    if key == "full_name":
        v = f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip()
        return v or None
    if key == "free_to_work":  # "authorized to work without sponsorship"
        return "Yes" if profile.get("work_authorized") and profile.get("needs_sponsorship") is False else None
    raw = profile.get(key)
    if key in YES_NO_KEYS:
        return None if raw is None else ("Yes" if raw else "No")
    if raw is None:
        return None
    v = str(raw).strip()
    return v or None


def plan_fill(fields: list[FieldInfo], profile: dict, answers: list[dict], resume_pdf: str | None, cover_letter: str | None,
              at_home: bool = False) -> Plan:
    """`at_home`: the job is known to be in the country that your details on working are about, India."""
    planner = _Planner(fields, profile, answers, resume_pdf, cover_letter, at_home)
    for f in fields:
        planner.look_at(f)
    return planner.plan


class _Planner:
    def __init__(self, fields: list[FieldInfo], profile: dict, answers: list[dict], resume_pdf: str | None,
                 cover_letter: str | None, at_home: bool):
        self.profile, self.answers, self.resume_pdf, self.cover_letter, self.at_home = profile, answers, resume_pdf, cover_letter, at_home
        self.plan = Plan()
        self._choices: dict[tuple[int, str], list[FieldInfo]] = {}
        for f in fields:
            if group := option_group(f):
                self._choices.setdefault(group, []).append(f)
        self._answered: set[tuple[int, str]] = set()  # the groups already dealt with
        self._in_cv = False  # among the fields of a line of your CV
        self._with_dates = self._lines_with_dates(fields)
        self._in_parts = any(classify(f.label) in ("state", "postal_code") or _A_CITY.search(f.label) for f in fields)  # your address

    @staticmethod
    def _lines_with_dates(fields: list[FieldInfo]) -> set[tuple[int, int]]:
        """The fields of a CV that a form asks for line by line: one job or school, and from when to when."""
        out: set[tuple[int, int]] = set()
        line: list[FieldInfo] = []
        for f in [*fields, FieldInfo(0, -1, "", "", label="Email")]:  # what's no part of a line ends it
            key = classify(f.label, f.name, f.id)
            if _CV_LINE.search(f.label) or (line and (key is None or key in ADDRESS)):
                line.append(f)
                continue
            if any(_SINCE_WHEN.search(x.label) for x in line):
                out |= {(x.frame, x.idx) for x in line}
            line = []
        return out

    def look_at(self, f: FieldInfo) -> None:
        if _LEAVE_EMPTY.search(f.label):
            return
        key = classify(f.label, f.name, f.id)
        if f.type == "password":  # yours alone, whatever it's called
            self._ask_for(f, not f.value)
        elif key == "yours" or (key in ONLY_WHERE_IT_INSISTS and not f.required):
            self._leave_alone(f)
        elif self._about_a_line_of_your_cv(f, key):
            self._leave(f)
        elif f.type == "file":
            self._file(f, key)
        elif group := option_group(f):
            self._one_of(group, f, key)
        elif f.type == "checkbox":
            self._checkbox(f, key)
        elif not f.value.strip():  # one that's filled already (by the site or by you) is left alone
            self._typed(f, key)

    def _about_a_line_of_your_cv(self, f: FieldInfo, key: str | None) -> bool:
        """Whether a field is about a line of your CV in a way that your details don't answer: where that employer or school is, or a job
        that you'd have to name the company of as well."""
        if _LOCATION.search(f.label):
            return self._in_cv
        starts, dated = bool(_CV_LINE.search(f.label)), (f.frame, f.idx) in self._with_dates
        self._in_cv = starts or (self._in_cv and (key is None or dated))
        if f.required or not dated:
            return False
        return key in ADDRESS or (key in _A_JOB and not all(self.profile.get(k) for k in _A_JOB))

    @staticmethod
    def _label(f: FieldInfo) -> str:
        return f.label or f.name or f.id or "(unlabelled field)"

    def _do(self, f: FieldInfo, op: str, value: str, key: str | None, asked: FieldInfo | None = None, others: list[tuple[str, str]] | None = None) -> None:
        self.plan.actions.append(Action(f.frame, f.idx, op, value, key or "", self._label(asked or f), others or []))

    def _leave(self, f: FieldInfo) -> None:
        """Yours to fill in: it's pointed out when the form insists on it."""
        self._ask_for(f, f.required)

    def _leave_alone(self, f: FieldInfo) -> None:
        """Nothing for a program: it's named as left on purpose, or as yours to fill in where the form insists on it."""
        if f.required:
            self._ask_for(f, not f.value)
        elif self._label(f) not in self.plan.sensitive:
            self.plan.sensitive.append(self._label(f))

    def _ask_for(self, f: FieldInfo, needed: bool) -> None:
        if needed and self._label(f) not in self.plan.needs_input:
            self.plan.needs_input.append(self._label(f))
            self.plan.left.append(f)

    # -------------------------------------------------------------- one method per kind of field
    def _file(self, f: FieldInfo, key: str | None) -> None:
        if f.value:
            return  # you've attached one
        if key == "resume" and self.resume_pdf:
            self._do(f, "upload", self.resume_pdf, key)
        else:
            self._leave(f)

    def _one_of(self, name: tuple[int, str], f: FieldInfo, key: str | None) -> None:
        group = self._choices[name]
        if name in self._answered or any(g.value for g in group):
            return
        self._answered.add(name)
        choice, said_by = self._option([g.option_label for g in group], f, key)
        target = next((g for g in group if g.option_label == choice), None) if choice else None
        if target:
            self._do(target, "check", choice or "", said_by, asked=f)
        else:
            self._leave(f)

    def _checkbox(self, f: FieldInfo, key: str | None) -> None:
        """Only what your yes-or-no details say is true ("I am authorized to work in India"); consent and terms boxes stay with you."""
        if f.value:
            return
        if key in YES_NO_KEYS and not _SAYS_NOT.search(f.label) and self._mine(f, key) == "Yes":
            self._do(f, "check", "Yes", key)
        else:
            self._leave(f)

    def _typed(self, f: FieldInfo, key: str | None) -> None:
        """Text boxes and lists."""
        said = self._answers(f, key)
        if f.tag == "select":
            choice, said_by = self._option(f.options, f, key)
            said = [(choice, said_by)] if choice else []
        if not said:
            return self._leave(f)
        (value, said_by), *others = said
        # The options of a list that isn't the browser's own show only once it's open: hands.choose picks the one that says any of it.
        op = "select" if f.tag == "select" else "choose" if _is_a_list(f) else "fill"
        self._do(f, op, value, said_by, others=others if op == "choose" else None)

    def _option(self, options: list[str], f: FieldInfo, key: str | None) -> tuple[str | None, str]:
        """The option that says what your details say, or else your saved answer, and which of them it was."""
        return next(((choice, by) for value, by in self._answers(f, key) if (choice := pick_option(options, value, by))), (None, ""))

    def _answers(self, f: FieldInfo, key: str | None) -> list[tuple[str, str]]:
        """What could go in, and where it's from: your detail for it, then the answer you saved. A list, and a box that a detail is for, take
        only an answer to that question, and one about you as a person only an answer to the very same."""
        mine = [(v, k) for k in self._details_for(f, key) if (v := self._mine(f, k))]
        alike = 1.0 if key in PERSONAL_KEYS else 0.5 if f.tag == "textarea" or not (key or _is_a_list(f)) else 0.75
        saved = match_answer(self._label(f), self.answers, alike)
        return mine + ([(saved["answer"], "ai_answer" if saved.get("by_ai") else "answer")] if saved else [])

    @staticmethod
    def _details_for(f: FieldInfo, key: str | None) -> tuple[str, ...]:
        if not key or (len(f.label) > A_LOT_TO_READ and not _is_a_list(f)):
            return ()
        where = key == "city" and _is_a_list(f) and re.search(r"\bwhere\b", f.label, re.I)  # "Where are you located?" can have countries to choose from
        return ("city", "state", "country") if where else (key,)

    def _mine(self, f: FieldInfo, key: str) -> str | None:
        """Your detail for a field, in the form it takes, if it's true there."""
        if key == "cover_letter":
            return self.cover_letter or None
        if key == "language":  # your resume and your letters are in it. As a word to type, it could be the language you program in
            return "English" if _is_a_list(f) else None
        value = None if key == "resume" else profile_value(key, self.profile)
        if not value:
            return None
        if key in YES_NO_KEYS:
            india = not ABROAD.search(f.label) and (self.at_home or re.search(r"\bindia\b", f.label, re.I))
            return value if (india or key not in WHERE_YOU_MAY_WORK) and (_is_a_list(f) or f.type == "checkbox" or asks_you(f.label)) else None
        if key == "experience_years" and (f.tag == "textarea" or (about_a_skill(f.label) and value != "0")):
            return None  # all your years aren't your years with Java, unless there are none
        if key == "city" and _is_a_list(f):
            return ", ".join(filter(None, (profile_value(k, self.profile) for k in ("city", "state", "country"))))  # there can be two of that name
        if key == "birth_date":
            return date_as(value, f.type, f.hint, f.label)
        if key == "street" and (re.search(r"street.*\bcity\b", f.label, re.I) or not (self._in_parts or re.search(r"street|1", f.label, re.I))):  # one box for all of it
            return ", ".join(filter(None, (profile_value(k, self.profile) for k in ADDRESS)))
        if key in ("city", "country") and len(where := [k for k in ("city", "state", "country") if re.search(rf"\b{k}\b", f.label, re.I)]) > 1:
            return ", ".join(filter(None, (profile_value(k, self.profile) for k in where)))  # "Your current city, state and country"
        return value
