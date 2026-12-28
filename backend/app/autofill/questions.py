"""What a form's question asks for: one of your details, a yes or no that you've given, or something that's yours alone. And which option
of a list says the same as your answer. Pure functions: no browser needed, easy to test.

Many of the rules and traps come from the questions of 128 real application forms, read on 29 Dec 2026 (Greenhouse publishes them):
"Will you require us to sponsor you to obtain work authorization?" had been answered as if it asked whether you're authorised, and
"Are you authorized to work in the United States?" with what's true in India. A wrong answer is worse than none."""

import re
from datetime import date

from ..textutil import tokens

# ------------------------------------------------------------------ yours alone, and about you as a person
YOURS_ALONE = re.compile(r"passport|aadhaar|aadhar|\bpan\b|social security|\bssn\b|\botp\b|\b(?:verification|confirmation|security|one[- ]time|access) (?:code|pin|pass ?code)\b"
                         r"|\bcode\b.*\b(?:sent|e-?mailed|texted)\b|\b(?:sent|e-?mailed|texted)\b.*\bcode\b", re.I)
SENSITIVE = re.compile(
    r"gender|\bsex\b|\brac(?:e|ial)\b|ethnic|veteran|disabilit|pronoun|sexual orientation|religio|\bcaste\b|marital|"
    r"date of birth|\bdob\b|\bage\b|nationality|citizenship|criminal|convict|background check|salary history",
    re.I,
)


def _whole(asked: str) -> re.Pattern:
    """A label that asks for this and nothing else: "State *" does, "Personal statement" and "State your reasons" don't."""
    return re.compile(rf"^\W*(?:what is (?:the )?|(?:please )?(?:select |choose |enter |provide |fill (?:out|in) ))?(?:(?:your|current|present|permanent|home|residential|primary)\s+)*(?:{asked})(?: here)?\W*$", re.I)


def _any(asked: str) -> re.Pattern:
    return re.compile(asked, re.I)


_AREA = r"(?:state|province|county|region|(?:union )?territory)"
_POSTAL = r"(?:(?:zip|postal|post|pin)\s*-?\s*code|zip)"
# Asked about before what's SENSITIVE, which is about all the rest ("Do you hold dual nationality?").
PERSONAL: list[tuple[str, re.Pattern]] = [
    ("citizenship", _whole(r"(?:country(?:\s*/\s*region)?\s+of\s+)?(?:citizenship|nationality)")),
    ("gender", _whole(r"gender|sex")),
    ("birth_date", _whole(r"(?:date of birth|d\.?o\.?b\.?|birth\s*date)(?:[\s(]+[dmy]+[/. -][dmy]+[/. -][dmy]+)?")),
]
PERSONAL_KEYS = {"citizenship", "gender", "birth_date", "sensitive"}
ONLY_WHERE_IT_INSISTS = PERSONAL_KEYS - {"citizenship"}

# ------------------------------------------------------------------ yes or no
_MAY_WORK = r"(?:\b(?:authori[sz]ed|allowed|eligible|entitled|permitted) to work\b|\bwork authori[sz]ation\b|\bright to work\b)"
YES_NO: list[tuple[str, re.Pattern]] = [
    ("free_to_work", _any(rf"{_MAY_WORK}.*\bwithout\b.*\b(?:sponsor|visa|work permit)")),
    # Goes by what's named first: "sponsor you to obtain work authorization". "Authorized to work, and will you need sponsorship?" asks two things.
    ("needs_sponsorship", _any(rf"^(?!.*{_MAY_WORK}.*\bsponsor).*(?:\bsponsor|\brequire\b.*\b(?:visa|work permit)\b)")),
    ("work_authorized", _any(rf"^(?!.*\b(?:sponsor|restrict|location requirement)).*{_MAY_WORK}")),
    ("willing_to_relocate", _any(r"^(?!.*(?:\bneed to relocat|\brelocation (?:assist|support|package|allowance)|\bsupport\b.*\brelocat)).*\brelocat")),
]
YES_NO_KEYS = {key for key, _ in YES_NO}
WHERE_YOU_MAY_WORK = {"free_to_work", "needs_sponsorship", "work_authorized"}  # true in one country, and not in another
A_YES_OR_NO = re.compile(r"^\W*(?:are|do|does|did|have|has|had|is|was|were|will|would|can|could|may|should)\b", re.I)
_ASKS_YOU = re.compile(r"\b(?:are|do|have|will|would|can) you\b", re.I)
_IN_YOUR_WORDS = re.compile(r"^\W*(?:please )?(?:why|how long|describe|explain|tell|reasons?)\b", re.I)  # "Describe your current role"
_ABOUT_ANOTHER_ANSWER = re.compile(r"^\W*(?:if|in case)\b", re.I)  # "If yes, please provide the details"
ABROAD = re.compile(
    r"\b(?:united states|(?-i:USA?|U\.S\.(?:A\.)?|UK|U\.K\.|EU|UAE|EEA)|america|united kingdom|britain|england|scotland|ireland|germany|france|netherlands|spain|italy|poland|portugal|"
    r"sweden|norway|denmark|finland|switzerland|austria|belgium|romania|czech\w*|hungary|europe(?:an)?|schengen|canada|mexico|brazil|australia|new zealand|singapore|"
    r"malaysia|indonesia|philippines|thailand|vietnam|japan|china|hong kong|taiwan|korea|israel|emirates|dubai|saudi|qatar|egypt|south africa)\b", re.I)

# ------------------------------------------------------------------ school: the 10th and the 12th class
_IN = r"(?:class|grade|std\.?|standard)\s*"
_CLASS_10 = rf"\b(?:{_IN}(?:10(?:th)?|xth|x)|10th|xth|ssc|sslc|matriculation|(?<!higher )(?<!senior )(?<!post )(?<!post-)secondary school)\b"
_CLASS_12 = (rf"\b(?:{_IN}(?:12(?:th)?|xii(?:th)?)|12th|xii(?:th)?|hsc|puc|(?:higher|senior) secondary|10\s*\+\s*2"
             r"|intermediate(?=\W+(?:percent|mark|board|college|year|score)))\b")
_CLASSES = re.compile(f"{_CLASS_10}|{_CLASS_12}", re.I)


def school_class(text: str) -> tuple[bool, bool]:
    """Whether a question is about your 10th class, and whether it's about your 12th. Your degree's marks, year and college answer neither."""
    return bool(re.search(_CLASS_10, text, re.I)), bool(re.search(_CLASS_12, text, re.I))


# ------------------------------------------------------------------ your details
_NOW = r"\b(?:current|present|most recent|latest)\b[\s(/]*(?:(?:or|and|&)\s*)?(?:(?:most recent|last|latest|previous)[\s)]*)?"
_PAY = r"(?:ctc|salary|compensation|package|pay|remuneration)\b"
DETAILS: list[tuple[str, re.Pattern]] = [
    ("resume", _any(r"resume|\bcv\b|curriculum vitae")),
    ("cover_letter", _any(r"cover\s*letter")),
    ("full_name", _any(r"^\W*(?:what is |please (?:enter|provide) )?(?:(?:your|full|legal|complete|candidate)\s*)*name\W*$|\bfirst (?:and|&) last names?\b")),
    ("first_name", _any(r"first\s*name|given\s*name|forename|\bfname\b|^\W*preferred name\W*$")),
    ("last_name", _any(r"last\s*name|surname|family\s*name|\blname\b")),
    ("email", _any(r"e-?mail")),
    ("phone", _any(r"^(?!.*(?:(?:device|phone) type|phone (?:country )?code|extension|^\W*(?:country|area|dial\w*) .*code\W*$)).*(?:phone|mobile|contact\s*(?:number|no)|whatsapp)")),
    ("linkedin_url", _any(r"linked\s*in")),
    ("github_url", _any(r"git\s*hub")),
    ("portfolio_url", _any(r"portfolio|personal\s*(?:web)?site|\bwebsite\b|\bblog\b")),
    ("street", _whole(r"(?:(?:mailing|postal|street|full|legal|residence)\s+)*address(?:\s*(?:line)?\s*1|\s*\(street\b[^)]*\))?|street(?:\s+name)?(?:\s*(?:and|&|/|,)\s*(?:house\s+)?(?:number|no\.?))?")),
    ("state", _whole(rf"(?=.*\b(?:state|province)\b){_AREA}(?:\s*(?:/|,|or|and|&)\s*{_AREA})*(?:\s+of\s+residence)?|address \(state\)|(?:what|which) state (?:are|do) you (?:currently )?(?:located|based|live|living|resid\w+)(?: in)?")),
    ("postal_code", _whole(rf"(?:(?:zip|postal|pin)\s*(?:/|or)\s*)?{_POSTAL}(?:\s*(?:/|or)\s*{_POSTAL})?(?:\s*\(current location\)|\s+of your (?:(?:primary|current|permanent|home)\s+)?(?:residence|address|home))?")),
    ("country", _any(r"^(?!.*\b(?:code|working in|work in|countries)\b).*\bcountry\b")),
    ("city", _any(r"^\W*(?:what is your )?(?:current |present )?(?:city|location)\b(?!\s*prefer)|where (?:are|do) you (?:currently |presently )?(?:based|live|located|living|resid\w+)"
                  r"|in (?:what|which) city|\baddress \(city\)|\bplace of residence\W*city\b")),
    ("college", _any(r"\bschool\b|college|university|institut")),
    ("major", _any(r"^(?!.*\bsecond\b).*(?:\bmajor\b|discipline|field of study|\bbranch\b|speciali[sz]ation|\bstream\b)")),
    ("degree", _any(r"^(?!.*\b(?:second|achieved|completed|obtained|earned)\b).*(?:\bdegree\b|qualification)")),
    ("graduation_year", _any(r"graduat\w*\s*(?:year|date)|year of (?:graduation|passing)|passing year|\bbatch\b|expected graduation")),
    ("cgpa", _any(r"\bc?gpa\b|cumulative grade|grade point")),
    ("current_ctc", _any(rf"^(?!.*\b(?:expect|desire)).*\b(?:current|present)\b(?:(?!variable|bonus|stock|equity)[^?.]){{0,30}}\b{_PAY}")),
    ("expected_ctc", _any(rf"^(?!.*\bcurrent\b).*(?:\b(?:expected|desired)\b[^?.]{{0,30}}\b{_PAY}|(?:salary|ctc|compensation|pay)\s*expectation)")),
    ("current_company", _any(_NOW + r"(?:payroll\s+)?(?:company|employer|firm|organi[sz]ation)|^\s*company\s*\*?\s*$|^\s*organi[sz]ation\s*\*?\s*$")),
    ("current_title", _any(_NOW + r"(?:job\s*)?(?:title|role|designation|position)|^\s*job title")),
    ("experience_years", _any(r"years?\s*of\s*(?:\w+\s+){0,2}experience|\b(?:total|overall|relevant)\s+(?:(?:professional|work)\s+)?experience")),
    ("notice_period", _any(r"notice\s*period|when can you (?:start|join)|how soon (?:can you|you can) (?:start|join)|earliest\s*(?:possible |available )?(?:start|joining)"
                           r"|available to (?:start|join)|joining date")),
    ("how_heard", _any(r"how did you (?:first )?(?:hear|find|learn|come to know)|where did you (?:hear|find)|source of (?:this )?application")),
    ("language", _any(r"\b(?:notification|communication|correspondence|preferred)s? language|language (?:for|of) (?:\w+ )?(?:notification|communication|correspondence|e-?mail)")),
]
# "How many years of experience in Java?": what's left of a label once the words that ask for all of it are gone.
_ALL_OF_IT = re.compile(r"\b(?:do|does|you|have|in|total|overall|your|of|now|work|working|professional|years?|so|far|to|date|the|are|is|as|today|with|us|currently|current)\b|\W|\d", re.I)


# "What is your current CTC and your notice period?" asks two things, and one of them would look like the whole answer.
_TWO_THINGS = re.compile(r"\band\b(?!\s*/\s*or\b)|&", re.I)
_BESIDES = {"current_ctc", "expected_ctc", "notice_period", "graduation_year", "degree", "cgpa", "email", "phone", "current_title", "current_company"}
_WHAT_IS_IT = re.compile(r"^\W*(?:what|where|which|how|when)\b", re.I)


def _first(rules: list[tuple[str, re.Pattern]], text: str) -> str | None:
    return next((key for key, rx in rules if rx.search(text)), None)


def _asks_two_things(label: str) -> bool:
    return bool(_TWO_THINGS.search(label)) and sum(1 for key, rx in DETAILS if key in _BESIDES and rx.search(label)) > 1


def classify(label: str, name: str = "", id_: str = "") -> str | None:
    """What a field asks for: the name of a detail, "sensitive", "yours" (alone), or None. By its label; a field's own name and id
    help out where that says nothing (Lever's urls[GitHub])."""
    text = " ".join(dict.fromkeys(x for x in (label, name.replace("_", " ").replace("[", " ").replace("]", " "), id_.replace("_", " ")) if x))
    said = label or text
    if YOURS_ALONE.search(said):
        return "yours"
    if about_you := _first(PERSONAL, said) or ("sensitive" if SENSITIVE.search(said) else None):
        return about_you
    if _ABOUT_ANOTHER_ANSWER.search(label) or any(school_class(said)) or _asks_two_things(label):
        return None
    yes_no = _first(YES_NO, said)
    if yes_no or A_YES_OR_NO.search(label):
        return yes_no  # "Do you have an agreement with your current employer?" doesn't ask who that is
    detail = _first(DETAILS, said) or _first(DETAILS, text)
    return None if detail in ("current_title", "current_company") and _IN_YOUR_WORDS.search(label) else detail


def asks_you(label: str) -> bool:
    """Whether a label puts a question to you that "Yes" answers. "Work authorization status" doesn't, and "What is your current location, and
    are you willing to relocate?" asks for more."""
    return bool(_ASKS_YOU.search(label) or A_YES_OR_NO.search(label)) and not _WHAT_IS_IT.search(label)


def about_a_skill(label: str) -> bool:
    """Whether "years of experience" goes on: in Java, with firewalls."""
    return bool(_ALL_OF_IT.sub("", re.split(r"experience", label, maxsplit=1, flags=re.I)[-1]))


# ------------------------------------------------------------------ your answer, the way a field takes it
_DATE_AS = re.compile(r"\b(d{1,2}|m{1,2}|y{4})([/. -])(d{1,2}|m{1,2}|y{4})\2(d{1,2}|m{1,2}|y{4})\b", re.I)
PLACEHOLDER_OPTION = re.compile(r"^\s*(select|choose|--|please)", re.I)
# Other words for the same answer, as a whole option.
_ALSO = {"male": ("man", "m"), "female": ("woman", "f"), "india": ("indian",),
         "delhi": ("new delhi", "delhi ncr"), "new delhi": ("delhi", "delhi ncr"), "bengaluru": ("bangalore",), "bangalore": ("bengaluru",),
         "gurugram": ("gurgaon",), "gurgaon": ("gurugram",),
         "company website": ("website", "careers page", "careers website", "careers site", "career site", "company careers page", "company career site", "corporate website")}


def date_as(iso: str, kind: str, *says: str) -> str | None:
    """A date the way a box takes it, by its kind or by what it `says`. None when it doesn't say: 03/04 is another day in another country."""
    if kind == "date":
        return iso
    said = next(filter(None, map(_DATE_AS.search, says)), None)
    if not said or {said[n][0].lower() for n in (1, 3, 4)} != {"d", "m", "y"}:
        return None
    d = date.fromisoformat(iso)
    parts = {"d": f"{d.day:02}", "m": f"{d.month:02}", "y": f"{d.year:04}"}
    return said[2].join(parts[said[n][0].lower()] for n in (1, 3, 4))


def _the_same(question: str, label: str) -> bool:
    asked, saved = (" ".join(x.lower().split()).strip(" *") for x in (label, question))
    return bool(saved) and saved == asked


def _is_most_of(question: str, label: str, more: int) -> bool:
    """Whether a label asks a saved question with a little around it (`more` words that count). "Relevant projects *" does ask for your
    projects; "Do you have experience with API testing? Describe it, with relevant projects" had got them, too, until 29 Dec 2026."""
    asked, saved = (" ".join(x.lower().split()).strip(" *") for x in (label, question))
    if not re.search(rf"(?<!\w){re.escape(saved)}(?!\w)", asked) or re.match(r"how (?:many|long|much|often)\b", asked):
        return False
    return more <= 2 or (len(saved.split()) > 3 and asked.startswith(saved))


def match_answer(label: str, answers: list[dict], least: float = 0.5) -> dict | None:
    """Best saved answer for a question: same words, or the saved question with a little around it. `least`: how alike they have to be, 1 for
    the very same words. Your 10th class never answers for your 12th, and a yes-or-no question isn't answered by what you saved on a topic. One
    that you approved for a form's own question (`only_there`) goes into no other: "Describe a project you're proud of" is half the same as
    "Describe a project that failed"."""
    if same := next((a for a in answers if a.get("answer") and _the_same(a.get("question", ""), label)), None):
        return same
    lt = set(tokens(_CLASSES.sub(" ", label)))
    if not lt:
        return None
    best, best_score = None, 0.0
    for a in answers:
        q = a.get("question", "")
        qt = set(tokens(_CLASSES.sub(" ", q)))
        if a.get("only_there") or not qt or school_class(q) != school_class(label) or (A_YES_OR_NO.search(label) and not A_YES_OR_NO.search(q)):
            continue
        score = len(lt & qt) / len(lt | qt)
        if score < 0.9 and _is_most_of(q, label, len(lt - qt)):
            score = 0.9
        if score > best_score:
            best, best_score = a, score
    return best if best_score >= least else None


def _pick_city(opts: list[str], value: str) -> str | None:
    """The option for your city, which is given as "Noida, Uttar Pradesh, India". Greater Noida is another one; of two Noidas, it's the one in
    your state."""
    city, *around = (p.strip().lower() for p in value.split(","))
    names = {city, *_ALSO.get(city, ())}
    parts = {o: [p.strip().lower() for p in re.split(r"[,/()|–-]", o) if p.strip()] for o in opts}
    fits = [o for o in opts if names.intersection(parts[o][:1])] or [o for o in opts if names.intersection(parts[o])]
    for place in around:
        if len(fits) > 1:
            fits = [o for o in fits if place in parts[o]] or fits
    return fits[0] if len(fits) == 1 else None


def to_search_for(value: str, key: str) -> str:
    """What to type into a list that you search in."""
    return value.split(",")[0] if key == "city" else value


def pick_option(options: list[str], value: str, key: str) -> str | None:
    """The option that says `value`, if there's one that clearly does: with "Yes, by a current employee" and "Yes, by a former one", a
    "Yes" says neither. For a saved answer, and for your gender, it has to say just that: "No" isn't what a long answer with a "no" in
    it means, and "Male" stands in "Female"."""
    opts = list(dict.fromkeys(o for o in options if o and not PLACEHOLDER_OPTION.match(o)))
    if key == "city":
        return _pick_city(opts, value)
    v = value.strip().lower()

    def only(fits: list[str]) -> str | None:
        return fits[0] if len(fits) == 1 else None

    def is_said_in(words: str, text: str) -> bool:
        return bool(words) and re.search(rf"(?<!\w){re.escape(words)}(?!\w)", text) is not None

    for said in (v, *_ALSO.get(v, ())):
        if same := [o for o in opts if o.strip().lower() == said]:
            return same[0]
    if key in YES_NO_KEYS:
        return only([o for o in opts if re.match(rf"\W*{re.escape(v)}\b", o, re.I)])  # "Yes, I am authorised…"
    fits = [o for o in opts if is_said_in(v, o.lower())]  # "India (IND)", not "British Indian Ocean Territory (IOT)"
    if fits or key in ("answer", "ai_answer", "gender"):
        return only(fits)
    # An option inside the value must be a word of its own: "No" isn't what "Technology Intern" says. The longest says the most.
    if inside := [o for o in opts if len(o.strip()) > 1 and is_said_in(o.strip().lower(), v)]:
        return max(inside, key=len)
    # "Bachelors Degree" for "Bachelor". Not for a number: your 0 years aren't "10 - 15" years.
    return only([o for o in opts if v in o.lower()]) if re.match(r"[a-z]{3}", v) else None
