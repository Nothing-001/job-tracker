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


def non_tech(title: str, roles: list[str]) -> bool:
    t = title.lower()
    if not NON_TECH.search(t) or STRONG_TECH.search(t):
        return False
    return not any(r.strip() and r.strip().lower() in t for r in roles)


# "5+ years of experience", "Minimum 4 years' experience", "3-5 yrs exp", "experience of min. 4 years". A number
# counts only with an experience word next to it, so "for over 40 years" or "a 4-year degree" don't.
_EXP_YEARS = re.compile(r"(?<![\d.])(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_EXP_WORD = re.compile(r"experience|\bexp\b|\byoe\b", re.I)
MAX_STATED_YEARS = 15  # above this it's company history ("with 20+ years of experience serving clients")


# Asked several times per posting on every list load; the answer only depends on the text. Large enough for every job on
# a tab: a smaller one would have forgotten each by the time the list is loaded again.
@lru_cache(maxsize=4096)
def stated_years(text: str | None) -> int | None:
    """The years of experience a job description asks for, or None when it states none.

    Descriptions state the overall requirement first and narrower ones after it ("5+ years of software
    engineering … 2+ years of machine learning"), and alternatives in the same order ("2+ years with a degree,
    OR 5+ years"), so the first stated figure is the one that counts."""
    if not text:
        return None
    for m in _EXP_YEARS.finditer(text):
        n = int(m.group(1))
        if n > MAX_STATED_YEARS:
            continue
        before = text[max(0, m.start() - 40) : m.start()]
        after = text[m.end() : m.end() + 80]
        if _EXP_WORD.search(after) or _EXP_WORD.search(before):
            return n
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
