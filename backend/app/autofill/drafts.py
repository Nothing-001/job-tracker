"""What a form still asks once your details are in: which of it the AI may draft an answer to, and what a draft has to show before
you see it. Pure functions, used by the form filler (it says what's open) and by the server (it asks the AI).

The AI knows your resume, your facts and the job, and nothing else. So it may draft what those can answer: your skills, your projects,
your reasons. The rest stays with you, also when a question isn't recognised: a promise ("I confirm that…"), your family, agreements
with an employer, pay, places and hours, and what's there to catch programs. Whether you've worked at the company needs no AI."""

import re

from ..textutil import norm_company, tokens
from .questions import classify


def _any(*asked: str) -> re.Pattern:
    return re.compile("|".join(asked), re.I)


# ------------------------------------------------------------------ what may be drafted
_ABOUT_YOUR_WORK = _any(
    r"\bexperience\b", r"hands-on", r"\b(?:worked|working) (?:on|with)\b", r"\b(?:used|using|familiar|proficien\w+|knowledge|expertise|skills?|certifi\w+)\b",
    r"\b(?:programming|coding|frameworks?|technolog\w+|tech stack)\b", r"\b(?:projects?|internships?|achievements?|accomplishments?|awards?|publications?|research)\b",
    r"\b(?:built|developed|designed|implemented|maintained|tested|automated|deployed)\b", r"\b(?:codeforces|codechef|leetcode|hackerrank|kaggle)\b")
_IN_YOUR_WORDS = _any(
    r"^\W*(?:please )?(?:describe|explain|tell (?:us|me)|walk (?:us|me)|share|give (?:us|me|an example)|summari[sz]e)\b", r"\bwhy (?:do|are|did|would|should|this|us|you)\b",
    r"^\W*why\b", r"\bwhat (?:interests|motivates|excites|attracts|inspires|makes you)\b", r"\bcan you give an example\b", r"\btell us (?:about|why|what)\b", r"\babout (?:you|yourself)\b",
    r"\binterested in (?:this|the|our|working)\b")
# Nothing that you've written says these, and an answer can bind you.
_YOURS_TO_SAY = _any(
    r"\bi (?:hereby )?(?:confirm|certify|agree|acknowledge|consent|declare|understand|accept|have read)\b", r"\bconsent", r"privacy|\bgdpr\b|\bpolicy\b|\bnda\b|confidential|non-?disclosure",
    r"acknowledge|signature|precaution", r"\bterms (?:and|&|of)\b", r"personal (?:data|information)", r"true and (?:correct|complete|accurate)", r"your full (?:legal )?name",
    r"relatives?\b|famil(?:y|ial)|friends?\b|spouse|partner\b|household|\bknow any|\breferr|related to",
    r"non-?compete|non-?solicit|garden leave|agreements?\b|restrict|bound by|conflict of|government|politic|\bboard\b|director\b|outside your|other (?:employment|jobs?|roles?)|these roles",
    r"lawsuit|litigation|\blegal|military|export|discrepanc|abscond|terminated|dismissed|disciplin", r"\bctc\b|salar|compensation|bonus|\boffers?\b|incentive|payroll|\bpay\b",
    r"\blocations?\b|\bbased in\b|\blocated\b|\boffices?\b|on-?site|hybrid|\bremote|\bshifts?\b|\broster|24x7|time-?zone|relocat|travel|commut|\breside|residence",
    r"available|availability|\bwilling|comfortable (?:with|working)|\bready to|\bnotice\b|start date|last working day|how soon|currently working",
    r"\blicen[cs]e\b|\brate (?:your|yourself)\b|\bon a scale\b", r"identify as|\bhealth (?:condition|issue)|medical|vaccin", r"\binterviewed\b|\bapplied\b|before our reach", r"second highest")
_TO_CATCH_PROGRAMS = _any(r"\bhow many [\w'’]+ (?:are|is) (?:in|there)\b", r"\bwhat is \d", r"\b(?:type|write|enter) the (?:word|number|letter)", r"\bone word\b|\bin a word\b")
_ABOUT_ANOTHER_ANSWER = _any(r"^\W*(?:if|in case)\b", r"\babove\b")
_SEVERAL = _any(r"\ball that apply\b", r"\b(?:select|choose|check|tick) all\b")  # a draft names one, and the rest would be missing

# ------------------------------------------------------------------ employers with a rule on AI
_AI = _any(r"\b(?:AI|A\.I\.|artificial intelligence|chat ?gpt|large language models?|LLMs?)\b")
_TO_APPLICANTS = _any(
    r"\b(?:my|your|this|the|an|job) application\b", r"\bapplication (?:process|materials?|form)\b", r"\bcover letters?\b", r"\bown (?:work|words)\b", r"\bplease\b",
    r"\b(?:my|your|the|all|these|written|generated|assisted) (?:answers|responses|submissions?|resumes?|cv)\b", r"\b(?:my|your|written|generated|assisted) applications\b",
    r"\b(?:these|this|above|following|application|screening) questions?\b", r"\b(?:interview|hiring|recruitment|recruiting|selection) process\b",
    r"\b(?:answers|responses|submissions|applications|resumes)\b.*\b(?:reject\w*|disqualif\w*|(?:not|n['’]t) be (?:considered|accepted|reviewed))\b")
_NOT_WANTED = _any(r"\b(?:not|never|no|without|cannot)\b", r"n['’]t\b", r"\b(?:prohibit|forbid|forbidden|refrain|avoid|disqualif|reject|disclos)\w*", r"\bagainst you\b")
_WAS_IT_USED = _any(r"^\W*(?:did|have|has|was|were) (?:you|your|this|any|AI)\b.*\b(?:us(?:e|ed|ing)|written|generated|assisted|prepared|help)\b")
_A_POLICY = _any(r"\bAI\b[^.]{0,60}\b(?:policy|policies|guidelines?|guidance|rules?)\b", r"\b(?:policy|policies|guidelines?|guidance|rules?)\b[^.]{0,60}\bAI\b")
_FOR_APPLICANTS = _any(r"\b(?:applicants?|candidates?|for (?:your )?applications?|(?:application|interview|hiring|recruitment|recruiting|selection) process)\b")
# "We use AI to help review applications", "have your application reviewed without AI assistance", "no decision is made by AI".
_THEIR_OWN_USE = _any(
    r"\bwe (?:(?:may|might|will|can|also|do not|don['’]t|never|currently|sometimes) )*(?:use|leverage|utili[sz]e|employ|rely)\b", r"\bdoes(?: not|n['’]t) use\b", r"\bdecisions?\b",
    r"\b(?:review|evaluat|assess|screen|process|analy[sz]|scor|consider|reject)\w*\b[^.]{0,30}\b(?:by|with|using|without|via|through)\b[^.]{0,20}\b(?:AI|artificial)\b",
    r"\bAI\b[^.]{0,20}\b(?:review|evaluat|assess|screen|read|scor)\w*\b", r"\bopt(?:ing)?[- ]?out\b")
_IN_AN_INTERVIEW = _any(r"\binterviewers?\b", r"\b(?:during|in) (?:(?:the|your|our|any|live) )*interviews?\b(?! process)")
A_SENTENCE = 400  # letters. What's longer is a job description without full stops


def rule_on_ai(text: str) -> str:
    """What an employer says about AI in an application: that it isn't wanted there, that you have to say whether you used it, or that there's a
    policy for you to read. "" when it says none of that. 4 of 128 real forms do. Only one of them says so in the question itself; the others
    in the note beside it, or about the whole process (29 Dec 2026)."""
    said = [s for s in (" ".join(s.split()) for s in re.split(r"\n+|(?<=[.!?])\s+", text)) if _AI.search(s) and len(s) < A_SENTENCE and not _THEIR_OWN_USE.search(s)]
    written = [s for s in said if _TO_APPLICANTS.search(s) and (not _IN_AN_INTERVIEW.search(s) or re.search(r"\bapplication", s, re.I))]
    policies = [s for s in said if _A_POLICY.search(s) and _FOR_APPLICANTS.search(s)]
    return (next((s for s in written if _NOT_WANTED.search(s) or _WAS_IT_USED.search(s)), "") or max(policies, key=len, default="")).strip(" *")


# ------------------------------------------------------------------ whether you've worked there
_WORKED = _any(r"\bwork(?:ed)? (?:for|at)\b", r"\bworked with us\b", r"\b(?:employed|contracted|engaged) (?:by|at|with|for|to)\b", r"\bemployee\b", r"\bconsulted (?:for|with)\b")
# Nor are you asked it by "employed by a competitor of Acme?" and "any restrictions, such as a non-compete, that keep you from being employed by Acme?"
_ANOTHER_MATTER = _any(r"\bknow any", r"relatives?\b|famil|friend", r"\breferr", r"\bapplied\b|\binterview", r"government|\bofficial\b", r"\b(?:client|customer|competitor|partner|vendor|supplier)s?\b",
                       r"agreement|restrict|contractual|obligat|non-?(?:compet|solicit|disclos)")


def norm_text(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", text.lower().replace("&", " and ")).split())


def names_them(text: str, company: str | None) -> bool:
    name = norm_company(company)
    return bool(name) and re.search(rf"\b{re.escape(name)}\b", norm_text(text)) is not None


def worked_here(label: str, company: str | None) -> bool:
    """"Have you previously been employed by Acme?" """
    asks_you = re.search(r"^\W*(?:have|are|were|did|do) you\b", label, re.I)
    if not asks_you or not _WORKED.search(label) or _ANOTHER_MATTER.search(label):
        return False
    return names_them(label, company) or bool(re.search(r"\b(?:our|this) (?:company|firm|organi[sz]ation|group)\b|\b(?:for|at|by|with) us\b", label, re.I))


# ------------------------------------------------------------------ what a draft has to show
_A_GAP = re.compile(r"\[[^\]\n]{0,60}\]")  # "[X%]": something you'd have to fill in first
_COMMON = {"experience", "hands", "development", "developer", "tools", "tool", "similar", "please", "describe", "share", "examples", "example", "including", "such", "languages", "language",
           "scope", "briefly", "currently", "previously", "overall", "personally", "maintained", "developed", "built", "used", "worked", "part", "activities", "management"}


def the_no_among(options: list[str]) -> str | None:
    """The option that says you never have: "No", or "No, I have never worked for Acme"."""
    fits = [o for o in options if re.match(r"\W*no\b", o, re.I)] or [o for o in options if re.search(r"\bnever\b", o, re.I)]
    return fits[0] if len(fits) == 1 else None


def is_quoted(quote: str, source: str) -> bool:
    """Whether these words really stand in there, whatever quotation marks, dashes and spaces they were copied with. "This … and that" can be
    from two places."""
    parts = [norm_text(p) for p in re.split(r"\.{3}|…", quote) if norm_text(p)]
    return bool(parts) and all(" " in p and p in norm_text(source) for p in parts)


def is_about(question: str, quote: str) -> bool:
    """Whether these words speak of what was asked. Python doesn't back Java, and reports made with Python aren't "Python or Shell for test
    automation"."""
    asked = {t for t in tokens(question) if t not in _COMMON}
    return not asked or len(asked & set(tokens(quote))) / len(asked) >= 1 / 3


def backs(quote: str, question: str, answer: str, options: list[str]) -> bool:
    """Whether the words quoted can back an answer. A yes or a no needs some about what was asked: that you know Python doesn't say that you
    don't know Docker. Another option of the form's needs those, or its own name in them."""
    if re.match(r"\W*(?:yes|no|not|never)\b", answer, re.I):
        return is_about(question, quote)
    return not options or is_about(question, quote) or is_about(answer, quote)


def leaves_a_gap(answer: str) -> bool:
    return bool(_A_GAP.search(answer))


# ------------------------------------------------------------------ which questions
def may_be_drafted(label: str, company: str | None) -> bool:
    """Whether the AI, or for "worked here before" your resume, can answer a question that a form asks you."""
    if classify(label) or any(rx.search(label) for rx in (_ABOUT_ANOTHER_ANSWER, _TO_CATCH_PROGRAMS, _SEVERAL)):
        return False
    if worked_here(label, company):
        return True
    return bool(_ABOUT_YOUR_WORK.search(label) or _IN_YOUR_WORDS.search(label)) and not _YOURS_TO_SAY.search(label)
