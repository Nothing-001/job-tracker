"""How well a posting fits your search, judged from its title, the experience it asks for and where it is.

Shared by discovery (filters and keyword scores), the AI review (what the model is shown, and the cap on its
score) and the Discover list (which stored postings still match your current settings).
"""

import re
from contextlib import suppress
from datetime import date, timedelta
from functools import lru_cache

from ..models import JobPosting
from .sources import RawPosting, is_indian

EARLY_LEVELS = ("intern", "fresher", "junior")

SENIOR = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|leader|manager|mgr|director|dir|head|vp|avp|svp|evp|vice president|"
    r"architect|distinguished|fellow|iii|iv)\b",
    re.I,
)
_ROLE_NOUN = r"(?:engineer|developer|sde|swe|scientist|analyst|programmer|mts|specialist|consultant|associate)"
LEVEL_TWO = re.compile(rf"\b{_ROLE_NOUN}[\s-]*(?:ii|2)\b|\bl2\b", re.I)  # "SDE-2", "Software Engineer II", "(L2)"
LEVEL_HIGH = re.compile(rf"\b{_ROLE_NOUN}[\s-]*(?:[3-9]|iii|iv|v)\b|\bl[3-9]\b", re.I)  # "Engineer 3", "L4"
TITLE_YEARS = re.compile(r"(?<![\d.])(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?|yoe)\b", re.I)

# Company boards list every department. A title naming one of these is skipped unless it also names engineering
# work (so "Software Engineer, Sales Platform" stays) or one of the roles you search for.
NON_TECH = re.compile(
    r"\b(?:sales|account (?:executive|manager|director)|industry executive|business development|"
    r"marketing|brand manager|public relations|communications (?:manager|specialist)|"
    r"finance|financial|accounting|accountant|accounts payable|payroll|tax|treasury|"
    r"compliance|legal|counsel|paralegal|privacy operations|investigations|"
    r"recruiter|recruiting|recruitment|talent acquisition|human resources|hr|people partner|"
    r"customer success|customer support|customer service|client partner|"
    r"curriculum|event|procurement|purchasing|facilities|office manager|executive assistant|administrative|"
    r"copywriter|content writer)\b",
    re.I,
)
STRONG_TECH = re.compile(
    r"software|developer|programmer|\bsde\b|\bswe\b|data scien|data engineer|machine learning|\bml\b|\bai\b|"
    r"deep learning|computer vision|\bnlp\b|firmware|embedded|back.?end|front.?end|full.?stack|devops|\bsre\b|"
    r"site reliability|cloud engineer|platform engineer|security engineer|research (?:engineer|scientist)|"
    r"applied scientist|analytics engineer|\bqa\b|test engineer|verification|validation|vlsi|asic|fpga|\brtl\b|"
    r"design engineer|hardware engineer|systems engineer|network engineer|robotics|automation engineer|"
    r"\bmts\b|technical staff",
    re.I,
)


def title_years(title: str | None) -> int | None:
    """The smallest number of years a title asks for ("Data Engineer (2-4 yrs)" → 2)."""
    found = [int(m.group(1)) for m in TITLE_YEARS.finditer(title or "")]
    return min(found) if found else None


def too_senior(title: str, level: str) -> bool:
    if level not in EARLY_LEVELS:
        return False
    if SENIOR.search(title) or LEVEL_HIGH.search(title):
        return True
    if level in ("intern", "fresher") and LEVEL_TWO.search(title):
        return True
    years = title_years(title)
    return years is not None and years >= (2 if level in ("intern", "fresher") else 3)


def level_in_years(title: str, stated: int | None) -> int:
    """About how many years of experience a job is for: what it states, else what its title says, else none."""
    if stated is None:
        stated = title_years(title)
    if stated is not None:
        return stated
    if SENIOR.search(title) or LEVEL_HIGH.search(title):
        return 6
    return 2 if LEVEL_TWO.search(title) else 0


# A trainee or an apprentice is often a full-time job for a fresher, so those aren't internships, unless their text calls them one.
_INTERNSHIP = re.compile(r"(?<![a-z])(?:intern(?:s|ship|ships)?|co-?op)(?![a-z])", re.I)  # also "Engineering Intern_2027_HW"
# The word alone says nothing in a text: most ask for an internship you've done, or offer one beside a job. Of 94 jobs that had it
# only there on 29 Dec 2026, six were internships.
_SORT = (r"(?:(?:(?:un)?paid|(?:full|part)[- ]time|remote|hybrid|on-?site|in-(?:office|person)|virtual|summer|winter|"
         r"[\w-]+[- ](?:week|month)s?),? )*")
_CALLED_ONE = re.compile("|".join((
    rf"\bthis (?:(?:(?:role|position|job|opportunity) )?is an? )?{_SORT}internship\b",  # "This is a paid, 6-month internship"
    rf"\bthe {_SORT}internship (?:is|will|covers?|focuses|includes?|runs?|lasts?|starts?)\b",  # "The 8-week internship covers"
    r"\b(?-i:As) an? (?:[\w/+#.&-]+ ){0,5}intern,? you\b",  # "As a Python Developer Intern, you will"
    r"\((?:on-?site|hybrid|remote) · internship\)",
    r"\btypes?\s*[:\u2013-]\s*intern(?:ship)?\b(?![^\n]{0,20}\b(?:full|permanent))",  # "Employment Type: Internship"
    r"\bfresher \(intern\)",  # "Experience: Fresher (Intern)"
)), re.I)


@lru_cache(maxsize=4096)
def _called_an_internship(text: str) -> bool:
    return bool(_INTERNSHIP.search(text) and _CALLED_ONE.search(text))  # the word first, which is quicker: few texts have it


def is_internship(title: str, text: str | None = None) -> bool:
    """Whether a job is an internship, by its title or by what its text calls it."""
    return bool(_INTERNSHIP.search(title)) or _called_an_internship(text or "")


def non_tech(title: str, roles: list[str]) -> bool:
    t = title.lower()
    if not NON_TECH.search(t) or STRONG_TECH.search(t):
        return False
    return not any(r.strip() and r.strip().lower() in t for r in roles)


# The years of experience a job asks for, read from its description: "5+ years", "3–5 yrs", "0.5 - 2 years", "two (2)
# years", "four or more years". Jobs that ask for too many are hidden, so a number that asks for nothing mustn't count.
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUMBER = rf"(?:(?<!\d)(?<!\d\.)\d{{1,2}}(?:\.\d+)?|\b(?:{'|'.join(_NUMBERS)}))"
_YEARS = re.compile(r"(?<![a-z])(?:years?|yrs?)\b")
_HOW_MANY = re.compile(
    rf"({_NUMBER})\s*(?:\(\d+\))?\s*(\+|plus|or more|more)?\s*((?:[-\u2010-\u2015\u2212~]|to|or)\s*{_NUMBER}\s*\+?)?[\s)\]}}]*$")
_EXP_WORD = re.compile(r"experience|\bexp\b|\byoe\b")
_AT_LEAST = re.compile(r"\b(?:min(?:imum)?\.?(?: of)?|at ?least)\s*$")
# "Up to 3 years" and "fresher to 3 years" are open to someone with none.
_AT_MOST = re.compile(r"(?:\b(?:up ?to|(?:less|fewer|(?:no|not) more) than|under|below|at most|max(?:imum)?\.?(?: of)?|"
                      r"(?:freshers?|months?)\s*(?:-|\u2013|to|or))|<)\s*$")
# "For over 10 years we have…" is the company's history, and "a degree or 5 years of experience" is met by the degree.
_NOT_ASKED = re.compile(r"\b(?:for (?:over|more than|nearly|almost)|last|past|next|every|within|or(?: at least| a minimum of)?)\s*$")
# "A 4 year Bachelor's degree"; "3 years of experience would be a plus".
_NOT_NEEDED = re.compile(r"[\s'\u2019]*(?:of )?(?:full[- ]time )?(?:bachelor|master|degree|diploma|education\b(?!\s*[:\u2013-]))|"
                         r"[^.,;:\n]*\b(?:a plus|preferred|desirable|an advantage|a bonus)\b")
# A heading that introduces wishes ("Preferred qualifications", "Nice to have"), at most two lines above. Further down it's
# mostly a section of its own ("Experience: 5–9 years").
_WISH = re.compile(r"^[^\w\n]*(?:the |what would be )?(?:prefer|desirable|bonus|(?:nice|good|great) to have)[^.:\n]*"
                   r"(?::?[^\S\n]*\n\s*(?:[^\n]+\n\s*){0,2}|:)[^\n]*\Z", re.M)
MAX_STATED_YEARS = 15  # above this it's company history ("with 20+ years of experience serving clients")


# Asked several times per posting on every list load; the answer only depends on the text. Large enough for every job on
# a tab: a smaller one would have forgotten each by the time the list is loaded again.
@lru_cache(maxsize=4096)
def stated_years(text: str | None) -> int | None:
    """The years of experience a job description asks for, or None when it asks for none.

    Descriptions state the overall requirement first and narrower ones after it ("5+ years of software
    engineering … 2+ years of machine learning"), and alternatives in the same order ("2+ years with a degree,
    OR 5+ years"), so the first figure that asks for something is the one that counts. It asks for something with the
    word experience or "minimum" next to it, or when it's written like a demand: "5+ years", "3–5 years"."""
    low = (text or "").lower()
    for unit in _YEARS.finditer(low):
        found = _HOW_MANY.search(low, max(0, unit.start() - 40), unit.start())
        if not found:
            continue
        first, more, upper = found.groups()
        years = _NUMBERS.get(first) or int(float(first))
        before, after = low[max(0, found.start() - 40) : found.start()], low[unit.end() : unit.end() + 80]
        if years > MAX_STATED_YEARS or _NOT_ASKED.search(before) or (not more and _NOT_NEEDED.match(after)):
            continue
        demand = (more or (upper and first[0].isdigit())) and unit.group().endswith("s")
        if not (demand or _AT_LEAST.search(before) or _EXP_WORD.search(after) or _EXP_WORD.search(before)):
            continue
        # a last line that's only "10 to 15 years" is for the whole job, whatever list it stands under
        the_last_line = not low[unit.end():].strip() and not before.rpartition("\n")[2].strip()
        if the_last_line or not _WISH.search(low, max(0, found.start() - 600), found.start()):
            return 0 if _AT_MOST.search(before) else years
    return None


def over_level(years: int | None, level: str) -> bool:
    """A job asking for 3+ years is above an intern, fresher or junior (0–2 years) search."""
    return years is not None and level in EARLY_LEVELS and years >= 3


# The years a job wants people to graduate in: "intended for 2026 and 2025 graduates only", "Year of Graduation 2028", "2026
# pass outs", "graduating by Spring 2027", "batch of 2026-27". A year next to anything else means something else: an
# internship's start, a posting date.
_MONTH = r"(?:(?:jan|feb|mar|apr|may|june?|july?|aug|sept?|oct|nov|dec)[a-z]*\.?,?|spring|summer|fall|autumn|winter)"
_SOME_YEARS = re.compile(rf"20[23]\d(?:[^\S\n]*(?:[,/&\u2010-\u2015-]|\b(?:and|or|to)\b)[^\S\n]*(?:(?:and|or)[^\S\n]+)?"
                         rf"(?:{_MONTH}[^\S\n]+)?20[23]\d|[^\S\n]*[/\u2010-\u2015-][^\S\n]*[23]\d\b(?![.,]\d))*(?!\d)", re.I)
_GRADUATES = (r"(?:graduat(?:e|es|ing|ed|ion)|grads?|batch(?:es)?|pass(?:ed|ing)?[ -]?outs?|(?:campus|university) hires?|"
              r"leadership development program(?:me)?s?)(?![a-z])")
_THEN_GRADUATES = re.compile(
    rf":?[^\S\n]+(?:(?:university|college|campus|engineering|fresh|new|[bm]\.?(?:tech|e)\.?)[^\S\n]+){{0,2}}{_GRADUATES}", re.I)
_GRADUATES_IN = re.compile(
    rf"\b(?:{_GRADUATES}|class of|passing|yop)((?:[^\S\n]*(?:[:(\u2010-\u2015-]|\b(?:of|in|from|the|year|date|is|on|or|before|after|by|"
    rf"than|no|later|between|since|until|end|expected|{_MONTH})(?![a-z])))*)[^\S\n]*$", re.I)
_A_DATE = re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?[^\S\n]+{_MONTH}[^\S\n]+$", re.I)  # "Posted 10 Dec 2026 Graduate Engineer"
_OR_LATER = re.compile(r"[^\S\n]*(?:\+|(?:or|and|&)?[^\S\n]*(?:later|after|onwards?|above)\b)", re.I)
_OR_EARLIER = re.compile(r"[^\S\n]*(?:or|and|&)[^\S\n]*(?:earlier|before)\b", re.I)
_JUST_A_WISH = re.compile(r"[^.;\n]{0,40}\b(?:preferred|preferably|a plus)\b", re.I)


@lru_cache(maxsize=4096)
def graduation_years(text: str) -> tuple[int, int] | None:
    """The first and the last year a job wants people to graduate in; None when it doesn't say. 0 and 9999 stand for "or
    earlier" and "or later". A text that says it more than once counts as the span of them all: rather let a job through
    than keep one from you."""
    first, last = 9999, 0
    for years in _SOME_YEARS.finditer(text):
        before, after = text[max(0, years.start() - 60) : years.start()], text[years.end() : years.end() + 60]
        led = _GRADUATES_IN.search(before)
        if not led and (_A_DATE.search(before) or not _THEN_GRADUATES.match(after)):
            continue
        if before[-1:].isalnum() or _JUST_A_WISH.match(after):
            continue
        how, named = led[1].lower().split() if led else [], [int(y[-2:]) + 2000 for y in re.findall(r"\d+", years[0])]
        until = {"by", "before", "until"} & set(how) or "no later than" in " ".join(how) or _OR_EARLIER.match(after)
        since = {"after", "since"} & set(how) or _OR_LATER.match(after)
        first, last = min(first, 0 if until else min(named)), max(last, 9999 if since else max(named))
    return (first, last) if last else None


def years_named(p: RawPosting | JobPosting) -> tuple[int, int] | None:
    """graduation_years of a job's title and text."""
    return graduation_years(f"{p.title}\n{p.description or ''}")


def takes(years: tuple[int, int] | None, year: int | None) -> bool | None:
    """Whether a job that names these years takes people who graduate in `year`. None when it names none, or yours isn't known."""
    return years[0] <= year <= years[1] if years and year else None


def graduates(first: int, last: int) -> str:
    """Those years in words: "2026 graduates", "2025–2026 graduates", "graduates up to 2027", "graduates from 2028"."""
    if first == 0:
        return f"graduates up to {last}"
    if last == 9999:
        return f"graduates from {first}"
    return f"{first} graduates" if first == last else f"{first}\u2013{last} graduates"


# ------------------------------------------------------------------ until when it takes applications
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_NAMED = rf"(?:{'|'.join(_MONTHS)})[a-z]*"
_DAY = (rf"\d{{1,2}}(?:st|nd|rd|th)?(?:\s+of)?[\s-]+{_NAMED}\b,?(?:[\s-]*20\d\d)?|{_NAMED}\s+\d{{1,2}}(?:st|nd|rd|th)?\b,?(?:\s*20\d\d)?|"
        r"\d{1,2}/\d{1,2}/20\d\d|20\d\d-\d\d-\d\d")
_LAST_DAY = re.compile(
    r"\b(?:(?:apply|register)(?:\s+[\w']+){0,5}?\s+(?:before|by|until|till)|deadline|last date|closing date|"
    r"(?:application|registration|posting) end date|(?:applications?|registrations?|window)\b[^.\n]{0,30}?\b(?:close[sd]?|until|till|end))"
    rf"(?:\s+(?:to apply|to register|for (?:applying|applications?|registrations?)))?(?:\s+(?:is|on|by))*\s*[:\u2013-]?\s*({_DAY})", re.I)


def _real_days(*tries: tuple[int, int, int]) -> list[date]:
    days = []
    for year, month, day in tries:
        with suppress(ValueError):  # 31 February, or a 13th month
            days.append(date(year, month, day))
    return days


def _meanings(said: str, posted: date) -> list[date]:
    """The days a date can stand for."""
    a, *more = (int(n) for n in re.findall(r"\d+", said))
    month = next((i for i, name in enumerate(_MONTHS, 1) if re.search(rf"(?<![a-z]){name}", said, re.I)), None)
    if month and not more:  # "9 December": of which year? The day closest to when the job was posted
        days = _real_days(*((posted.year + n, month, a) for n in (-1, 0, 1)))
        return sorted(days, key=lambda day: abs(day - posted))[:1]
    if month:
        return _real_days((more[0], month, a))
    if "-" in said:
        return _real_days((a, more[0], more[1]))
    return _real_days((more[1], more[0], a), (more[1], a, more[0]))  # "12/08/2026", in India or in America


@lru_cache(maxsize=4096)
def apply_by(text: str, posted: date) -> date | None:
    """The last day a job takes applications, when its text names one: "Apply before December 9, 2026", "Application closing date:
    9 Dec". The latest if there are several, or if it can be read in two ways. Not a day long before or after it was posted."""
    days = [day for m in _LAST_DAY.finditer(text) for day in _meanings(m[1], posted)]
    return max((day for day in days if timedelta(days=-60) <= day - posted <= timedelta(days=400)), default=None)


# ------------------------------------------------------------------ since when it's been up
# "DelhiPosted: 18/07/2026Views: 13", "Posted on CodeMBS: 29 Nov 2026", "Posted on Thales's own careers page on 13 Nov 2026; we last
# checked it was still open on 4 Dec 2026". What a company "published" in May was its results.
_UP_SINCE = re.compile(
    r"(?:posted|published|went up|posting dates?)(?:/updated)?"
    r"(?: on(?:(?: (?!(?:apply|before|by|until|till|last|clos\w+|deadline)\b)[^\W\d][\w'\u2019]*){1,4}?(?: on)?)?)?"
    rf"\s*[:\u2013-]?\s*({_DAY})", re.I)
_STILL_UP = re.compile(rf"\b(?:(?:updated|refreshed|renewed)(?: on)?|open on(?: [\w'\u2019]+ on)?)\s*[:\u2013-]?\s*({_DAY})", re.I)


@lru_cache(maxsize=4096)
def up_since(text: str, seen: date) -> date | None:
    """The day an ad says it was posted, or later on updated or still open; None when it doesn't say when it was posted. Of several,
    and of a date that can be read in two ways, the latest that had come when the app saw it (`seen`): rather let a job through than
    keep one from you."""
    def days(says: re.Pattern[str]) -> list[date]:
        return [day for m in says.finditer(text) for day in _meanings(m[1], seen) if day <= seen]

    posted = days(_UP_SINCE)
    return max(posted + days(_STILL_UP)) if posted else None


def in_words(day: date) -> str:
    """ "9 Dec", with its year when that isn't this one."""
    return f"{day.day} {day:%b}" + (f" {day.year}" if day.year != date.today().year else "")


# ------------------------------------------------------------------ remote roles
# What's left of a remote location once these words are removed is the place it's tied to: "Remote - Ireland",
# "Remote-Friendly (Travel Required) | San Francisco, CA". A bare "Remote" names no place.
_REMOTE_NOISE = re.compile(
    r"\b(?:remote(?:ly)?|friendly|first|fully|full|hybrid|wfh|work|from|home|based|travel|required|requires|"
    r"preferred|optional|or|and|in|onsite|on|site|office|only|ok|flexible|time|zones?|tz|location|locations|any|"
    r"position|role|job|opportunity|eligible|candidates?|within|the|of|a|an|possible|available|per|week)\b|[^a-z\s]",
    re.I,
)
_OPEN_TO_ALL = re.compile(r"\b(?:worldwide|anywhere|global(?:ly)?|apac|asia)\b", re.I)


def remote_open_to_india(location: str) -> bool:
    """A remote role is open to someone in India when it names India (or a city there), says it's open
    worldwide or across Asia, or names no place at all. 'Remote - Ireland' or 'Remote - CA' is not."""
    if is_indian(location) or _OPEN_TO_ALL.search(location):
        return True
    return not _REMOTE_NOISE.sub(" ", location.lower()).split()


# ------------------------------------------------------------------ what the AI reviewer reads
# A line that says who the job is for, and one that's the same in every posting of a company.
_ASKS = re.compile(
    r"experience|\b(?:years?|yrs?)\b|degree|bachelor|master['\u2019]?s\b|\b[bm]\.?\s?(?:tech|e|sc)\b|graduat|\bbatch|pass(?:ed|ing)?[ -]?outs?|"
    r"enrol|students?\b|fresher|skill|knowledge|proficien|familiar|understanding of|expert|eligib|qualif|requir|must|hands[- ]on|"
    r"fluen|certif|abilit|able to|background in|exposure to|strong", re.I)
_BOILERPLATE = re.compile(
    r"equal (?:employment )?opportunit|regardless of|without regard|discriminat|\brace\b|religio|sexual|veteran|disabilit|accommodat|"
    r"inclusi|diversity|insurance|parental|wellness|wellbeing|well-being|perks|privacy|fraud|scam|recruitment agenc|"
    r"founded in|our mission|our purpose|our values|we believe|fortune \d|awards?\b|headquarter|recruiters? will|apply now|talent community", re.I)
_SENTENCES = re.compile(r"(?<=[.;!?])\s+")


def _is_heading(line: str) -> bool:
    return len(line) <= 60 and line[:1].isalnum() and line[-1] not in ".;,"


def job_excerpt(text: str | None, limit: int = 4000, head: int = 1600) -> str:
    """The part of a long description the AI reads: its opening, then the lines that say who the job is for, each with the
    heading above it, then what else fits of what isn't boilerplate; all in their own order. Short ones are sent whole.

    It used to look for a heading like "Requirements". For three jobs in ten there was none it knew ("The Essentials - You
    Will Have"), and the AI judged them by their opening alone."""
    t = (text or "").strip()
    if len(t) <= limit:
        return t
    parts = [s for line in t.splitlines() if line.strip() for s in (_SENTENCES.split(line.strip()) if len(line) > 300 else [line.strip()])]
    boilerplate = [bool(_BOILERPLATE.search(p)) for p in parts]
    chosen: dict[int, str] = {}
    room = limit

    def take(i: int) -> None:
        nonlocal room
        above = next((j for j in range(i - 1, max(-1, i - 25), -1) if _is_heading(parts[j])), None)
        for j in (above, i):
            if j is not None and j not in chosen and len(parts[j]) + 3 <= room:
                chosen[j] = parts[j]
                room -= len(parts[j]) + 3  # with its line break, and "…" where something was left out

    order = [i for i, p in enumerate(parts) if not boilerplate[i]]
    for i in order:
        if limit - room >= head:
            break
        take(i)
    for i in [i for i in order if _ASKS.search(parts[i])] + order:
        take(i)
    out, last = [], -1
    for i in sorted(chosen):
        out += ["\u2026"] * (i > last + 1) + [chosen[i]]
        last = i
    return "\n".join(out)
