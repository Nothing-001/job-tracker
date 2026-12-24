"""How well a posting fits your search, judged from its title, the experience it asks for and where it is.

Shared by discovery (filters and keyword scores), the AI review (what the model is shown, and the cap on its
score) and the Discover list (which stored postings still match your current settings).
"""

import re
from functools import lru_cache

from .sources import is_indian

EARLY_LEVELS = ("intern", "fresher", "junior")

SENIOR = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|leader|manager|mgr|director|head|vp|avp|svp|evp|vice president|"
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


# A trainee or an apprentice is often a full-time job for a fresher, so those aren't internships.
_INTERNSHIP = re.compile(r"\b(?:intern(?:s|ship|ships)?|co-?op)\b", re.I)


def is_internship(title: str) -> bool:
    return bool(_INTERNSHIP.search(title))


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
    rf"({_NUMBER})\s*(?:\(\d+\))?\s*(\+|plus|or more)?\s*((?:[-\u2010-\u2015\u2212~]|to|or)\s*{_NUMBER}\s*\+?)?[\s)]*$")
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
        if not _WISH.search(low, max(0, found.start() - 600), found.start()):
            return 0 if _AT_MOST.search(before) else years
    return None


def over_level(years: int | None, level: str) -> bool:
    """A job asking for 3+ years is above an intern, fresher or junior (0–2 years) search."""
    return years is not None and level in EARLY_LEVELS and years >= 3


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
_REQ_HEAD = re.compile(
    r"^[ \t]*(?:[#*•·\-–]+[ \t]*)?(?:(?:basic|minimum|preferred|required|key|desired|must[- ]have)[ \t]+)?"
    r"(?:requirements?|qualifications?|what you(?:'|’)ll need|what you need|what you(?:'|’)ll bring|"
    r"what we(?:'|’)re looking for|what we look for|who you are|you have|you bring|about you|your profile|"
    r"skills (?:and|&) experience|experience required|required experience|eligibility|must haves?)\b[^\n]{0,60}$",
    re.I | re.M,
)
_YEARS_LINE = re.compile(r"\d\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*)?(?:years?|yrs?)\b", re.I)


def job_excerpt(text: str | None, limit: int = 4000, head: int = 1600) -> str:
    """The part of a long description the AI reads: the opening, then the requirements section (where years of
    experience and must-have skills usually are). Short descriptions are sent whole."""
    t = (text or "").strip()
    if len(t) <= limit:
        return t
    starts = [m.start() for m in _REQ_HEAD.finditer(t)]
    later = [s for s in starts if s >= head]
    if later:
        return f"{t[:head].rstrip()}\n…\n{t[later[0] : later[0] + limit - head].strip()}"
    if starts:  # the requirements begin early: a straight cut covers them
        return t[:limit]
    lines = [line.strip() for line in t[head:].splitlines() if _YEARS_LINE.search(line)]
    return t[:head].rstrip() + ("\n…\n" + "\n".join(lines)[: limit - head] if lines else "")
