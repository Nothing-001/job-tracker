"""Decide how to fill a form from the applicant profile. Pure functions: no browser needed, easy to test.

Rules:
- A field is filled only from an explicit profile value or a saved answer whose question matches.
- Demographic / identity questions (gender, ethnicity, disability, date of birth, ID numbers...) are never touched.
- Yes/no questions are answered only when the corresponding profile flag is set.
- Fields that already contain something are left alone.
- Consent / terms checkboxes are left for you, and so is every password.
- A box that says it's to be left empty is ("This input is for robots only").
"""

import re
from dataclasses import dataclass, field

from ..textutil import tokens

SENSITIVE = re.compile(
    r"gender|sex\b|race|ethnic|veteran|disabilit|pronoun|sexual orientation|religio|caste|marital|"
    r"date of birth|\bdob\b|\bage\b|nationality|citizenship|passport|aadhaar|aadhar|\bpan\b|social security|\bssn\b|"
    r"criminal|convict|background check|salary history",
    re.I,
)

_CURRENT = r"current\s*(?:(?:/|or|and|&)\s*(?:last|latest|previous|most\s*recent)\s*)?"
RULES: list[tuple[str, re.Pattern]] = [
    ("resume", re.compile(r"resume|\bcv\b|curriculum vitae", re.I)),
    ("cover_letter", re.compile(r"cover\s*letter", re.I)),
    ("first_name", re.compile(r"first\s*name|given\s*name|forename|\bfname\b", re.I)),
    ("last_name", re.compile(r"last\s*name|surname|family\s*name|\blname\b", re.I)),
    ("full_name", re.compile(r"^\s*(?:full\s*|legal\s*|your\s*|candidate\s*)?name\s*\*?\s*$", re.I)),
    ("email", re.compile(r"e-?mail", re.I)),
    ("phone", re.compile(r"phone|mobile|contact\s*(?:number|no)|whatsapp", re.I)),
    ("linkedin_url", re.compile(r"linked\s*in", re.I)),
    ("github_url", re.compile(r"git\s*hub", re.I)),
    ("portfolio_url", re.compile(r"portfolio|personal\s*(?:web)?site|\bwebsite\b|\bblog\b", re.I)),
    ("country", re.compile(r"\bcountry\b", re.I)),
    ("city", re.compile(r"^\s*(?:current\s*)?(?:city|location)\b|where (?:are you|do you) (?:based|live)", re.I)),
    ("college", re.compile(r"\bschool\b|college|university|institut", re.I)),
    ("degree", re.compile(r"\bdegree\b|qualification", re.I)),
    ("major", re.compile(r"\bmajor\b|discipline|field of study|\bbranch\b|speciali[sz]ation|\bstream\b", re.I)),
    ("graduation_year", re.compile(r"graduat\w*\s*(?:year|date)|year of (?:graduation|passing)|passing year|\bbatch\b|expected graduation", re.I)),
    ("cgpa", re.compile(r"\bc?gpa\b|cumulative grade|grade point|percentage", re.I)),
    ("current_company", re.compile(_CURRENT + r"(?:company|employer|organi[sz]ation)|^\s*company\s*\*?\s*$|^\s*organi[sz]ation\s*\*?\s*$", re.I)),
    ("current_title", re.compile(_CURRENT + r"(?:job\s*)?(?:title|role|designation|position)|^\s*job title", re.I)),
    ("experience_years", re.compile(r"years?\s*of\s*(?:total\s*|relevant\s*|professional\s*|work\s*)?experience|total\s*experience", re.I)),
    ("notice_period", re.compile(r"notice\s*period|when can you (?:start|join)|earliest\s*(?:start|joining)|available to (?:start|join)|joining date", re.I)),
    ("current_ctc", re.compile(r"current\s*(?:ctc|salary|compensation|package|pay)", re.I)),
    ("expected_ctc", re.compile(r"expected\s*(?:ctc|salary|compensation|package|pay)|salary\s*expectation|desired\s*(?:salary|compensation)", re.I)),
    ("work_authorized", re.compile(r"authori[sz]ed to work|work authori[sz]ation|legally (?:allowed|eligible|authori[sz]ed) to work|right to work|eligible to work", re.I)),
    ("needs_sponsorship", re.compile(r"sponsor", re.I)),
    ("willing_to_relocate", re.compile(r"relocat", re.I)),
    ("how_heard", re.compile(r"how did you (?:hear|find|learn)|where did you (?:hear|find)|source of (?:this )?application", re.I)),
]
YES_NO_KEYS = {"work_authorized", "needs_sponsorship", "willing_to_relocate"}
# Fields a saved answer can go in: typed ones, and custom lists (the answer picks the option).
TEXT_TYPES = {"text", "email", "tel", "url", "number", "textarea", "combobox", "listbox", ""}
PLACEHOLDER_OPTION = re.compile(r"^\s*(select|choose|--|please)", re.I)
# "Leave this field blank", but not "LinkedIn URL (leave blank if you don't have one)".
_LEAVE_EMPTY = re.compile(r"\brobots? only\b|\bif you(?:'|’)?(?:re| are) (?:a )?human\b"
                          r"|^(?!.*\b(?:if|unless|when)\b).*\b(?:leave|keep) (?:(?:this|the) )?(?:field |box |input )?(?:blank|empty)\b", re.I)
# A line of your CV: "Job title, Company, Location, From, To". That location is the employer's or the school's, not where you live.
_CV_LINE = re.compile(r"^\W*(?:(?:job )?title|position|company|employer|organi[sz]ation|school|college|university|institution|degree|major|field of study)\W*$", re.I)
_LOCATION = re.compile(r"^\W*location\W*$", re.I)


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


@dataclass
class Action:
    frame: int
    idx: int
    op: str  # fill | select | check | upload | choose (open a custom list, pick the matching option)
    value: str
    key: str
    label: str


@dataclass
class Plan:
    actions: list[Action] = field(default_factory=list)
    needs_input: list[str] = field(default_factory=list)
    sensitive: list[str] = field(default_factory=list)


def classify(label: str, name: str = "", id_: str = "") -> str | None:
    text = " ".join(x for x in (label, name.replace("_", " ").replace("[", " ").replace("]", " "), id_.replace("_", " ")) if x)
    if SENSITIVE.search(label or text):
        return "sensitive"
    for key, rx in RULES:
        if rx.search(label) or (not label and rx.search(text)):
            return key
    # Fall back to name/id when the label didn't match anything (e.g. Lever's urls[GitHub]).
    for key, rx in RULES:
        if rx.search(text):
            return key
    return None


def profile_value(key: str, profile: dict) -> str | None:
    if key == "full_name":
        v = f"{profile.get('first_name', '')} {profile.get('last_name', '')}".strip()
        return v or None
    raw = profile.get(key)
    if key in YES_NO_KEYS:
        return None if raw is None else ("Yes" if raw else "No")
    if raw is None:
        return None
    v = str(raw).strip()
    return v or None


def match_answer(label: str, answers: list[dict]) -> str | None:
    """Best saved answer for a free-text question: same words, or the saved question contained in the label."""
    lt = set(tokens(label))
    if not lt:
        return None
    best, best_score = None, 0.0
    for a in answers:
        q = a.get("question", "")
        qt = set(tokens(q))
        if not qt:
            continue
        score = len(lt & qt) / len(lt | qt)
        if q.strip().lower() in label.lower():
            score = max(score, 0.9)
        if score > best_score:
            best, best_score = a.get("answer"), score
    return best if best_score >= 0.5 else None


def pick_option(options: list[str], value: str, key: str) -> str | None:
    opts = [o for o in options if o and not PLACEHOLDER_OPTION.match(o)]
    v = value.strip().lower()
    if key in YES_NO_KEYS:
        for o in opts:
            if o.strip().lower().startswith(v):  # "Yes" / "Yes, I am authorised…"
                return o
        return None
    for o in opts:
        if o.strip().lower() == v:
            return o
    for o in opts:
        ol = o.strip().lower()
        # An option inside the value must be a word of its own: "No" isn't what "Technology Intern" says.
        if v and len(ol) > 1 and (v in ol or re.search(rf"(?<!\w){re.escape(ol)}(?!\w)", v)):
            return o
    return None


def plan_fill(fields: list[FieldInfo], profile: dict, answers: list[dict], resume_pdf: str | None, cover_letter: str | None) -> Plan:
    planner = _Planner(fields, profile, answers, resume_pdf, cover_letter)
    for f in fields:
        planner.look_at(f)
    return planner.plan


class _Planner:
    def __init__(self, fields: list[FieldInfo], profile: dict, answers: list[dict], resume_pdf: str | None,
                 cover_letter: str | None):
        self.profile, self.answers, self.resume_pdf, self.cover_letter = profile, answers, resume_pdf, cover_letter
        self.plan = Plan()
        self._radios: dict[tuple[int, str], list[FieldInfo]] = {}
        for f in fields:
            if f.type == "radio" and f.group:
                self._radios.setdefault((f.frame, f.group), []).append(f)
        self._answered: set[tuple[int, str]] = set()  # radio groups already dealt with
        self._in_cv = False  # among the fields of a line of your CV

    def look_at(self, f: FieldInfo) -> None:
        if _LEAVE_EMPTY.search(f.label):
            return
        key = classify(f.label, f.name, f.id)
        if not _LOCATION.search(f.label):
            self._in_cv = bool(_CV_LINE.search(f.label)) or (self._in_cv and key is None)
        if f.type == "password":  # yours alone, whatever it's called
            self._ask_for(f, not f.value)
        elif key == "sensitive":
            if self._label(f) not in self.plan.sensitive:
                self.plan.sensitive.append(self._label(f))
        elif f.type == "file":
            self._file(f, key)
        elif f.type == "radio":
            self._radio(f, key)
        elif f.type == "checkbox":
            self._checkbox(f, key)
        elif self._in_cv and _LOCATION.search(f.label):
            self._leave(f)
        elif not f.value.strip():  # one that's filled already (by the site or by you) is left alone
            self._typed(f, key)

    @staticmethod
    def _label(f: FieldInfo) -> str:
        return f.label or f.name or f.id or "(unlabelled field)"

    def _do(self, f: FieldInfo, op: str, value: str, key: str | None, asked: FieldInfo | None = None) -> None:
        self.plan.actions.append(Action(f.frame, f.idx, op, value, key or "", self._label(asked or f)))

    def _leave(self, f: FieldInfo) -> None:
        """Yours to fill in: it's pointed out when the form insists on it."""
        self._ask_for(f, f.required)

    def _ask_for(self, f: FieldInfo, needed: bool) -> None:
        if needed and self._label(f) not in self.plan.needs_input:
            self.plan.needs_input.append(self._label(f))

    # -------------------------------------------------------------- one method per kind of field
    def _file(self, f: FieldInfo, key: str | None) -> None:
        if key == "resume" and self.resume_pdf:
            self._do(f, "upload", self.resume_pdf, key)
        else:
            self._leave(f)

    def _radio(self, f: FieldInfo, key: str | None) -> None:
        name = (f.frame, f.group or f"#{f.idx}")
        group = self._radios.get(name, [f])
        if name in self._answered or any(g.value for g in group):
            return
        self._answered.add(name)
        value = profile_value(key, self.profile) if key else None
        choice = pick_option([g.option_label for g in group], value, key or "") if value else None
        target = next((g for g in group if g.option_label == choice), None) if choice else None
        if target:
            self._do(target, "check", choice or "", key, asked=f)
        else:
            self._leave(f)

    def _checkbox(self, f: FieldInfo, key: str | None) -> None:
        """Only explicit yes/no profile answers; consent and terms boxes stay with you."""
        if f.value:
            return
        if key in YES_NO_KEYS and profile_value(key, self.profile) == "Yes":
            self._do(f, "check", "Yes", key)
        else:
            self._leave(f)

    def _typed(self, f: FieldInfo, key: str | None) -> None:
        """Text boxes and lists."""
        value = self._value(f, key)
        if value is not None and f.tag == "select":
            value = pick_option(f.options, value, key or "") or None
        if value is None:
            self._leave(f)
        elif f.tag == "select":
            self._do(f, "select", value, key or "answer")
        elif f.tag == "listbox" or f.type == "combobox":
            # The options show only once the list is open: the runner picks the one matching `value` (pick_option).
            self._do(f, "choose", value, key or "answer")
        else:
            self._do(f, "fill", value, key or "answer")

    def _value(self, f: FieldInfo, key: str | None) -> str | None:
        value = None
        if key == "cover_letter":
            value = self.cover_letter or None
        elif key and key != "resume":
            value = profile_value(key, self.profile)
        if value is None and f.type in TEXT_TYPES and (f.tag == "textarea" or not key):
            value = match_answer(self._label(f), self.answers)
        return value
