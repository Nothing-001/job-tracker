"""Parsing Gmail API messages and classifying job emails with rules (the AI path refines this)."""

import base64
import re
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parseaddr
from functools import cached_property
from urllib.parse import unquote, urlsplit

from ..clock import utcnow
from ..textutil import html_anchors, html_to_text, parse_iso
from .job_boards import JOB_BOARDS
from .sources import is_indian

# Applicant-tracking systems and assessment platforms send on behalf of employers: never the "company".
PLATFORM_DOMAINS = (
    "greenhouse.io", "greenhouse-mail.io", "lever.co", "myworkday.com", "workday.com", "ashbyhq.com",
    "smartrecruiters.com", "icims.com", "successfactors.com", "taleo.net", "jobvite.com", "workable.com",
    "recruitee.com", "bamboohr.com", "zohorecruit.com", "keka.com", "darwinbox.in", "freshteam.com",
    "hackerrank.com", "hackerearth.com", "codesignal.com", "codility.com", "mettl.com", "mercer.com", "shl.com",
    "imocha.io", "testgorilla.com", "hirevue.com", "interviewbit.com", "glider.ai",
    "cloud.oracle.com", "oraclecloud.com",  # Oracle Recruiting Cloud sends mail for JPMorgan and many others
)
JOB_BOARD_DOMAINS = (
    *(d for b in JOB_BOARDS for d in b.domains if d not in PLATFORM_DOMAINS),
    "adzuna.in", "hirect.in", "freshersworld.com", "jooble.org",
)
ASSESSMENT_DOMAINS = (
    "hackerrank.com", "hackerearth.com", "codesignal.com", "codility.com", "mettl.com", "shl.com", "imocha.io",
    "testgorilla.com", "hirevue.com", "interviewbit.com", "glider.ai",
)
PERSONAL_DOMAINS = (
    "gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "live.com",
    "icloud.com", "proton.me", "protonmail.com", "rediffmail.com",
)

# LinkedIn's own account mail is never about a job: connection requests, sign-in checks, billing, newsletters
# and marketing. It matched the search only because it comes from linkedin.com, so it's neither read nor sent to the AI.
NOISE_SENDERS = (
    "invitations@linkedin.com", "security-noreply@linkedin.com", "billing-noreply@linkedin.com",
    "editors-noreply@linkedin.com", "linkedin@em.linkedin.com",
)
NOISE_DOMAINS = ("em.linkedin.com", "e.linkedin.com")

# Superset, which colleges run placements on, writes the company and the role in the subject. Asked about these, the AI
# called an opening a job alert, other mail or even an application you'd sent, so the rules read them:
#   "BITS Placement Unit :: Open for application - V-Guard's Job Profile : Graduate Engineer Trainee"
#   "BITS Placement Unit :: Application submitted: V-Guard's Graduate Engineer Trainee"
_CAMPUS_OPENING = re.compile(r":: Open for application - (?P<company>.+)['’]s Job Profile\s*:\s*(?P<role>.+)$", re.I)
_CAMPUS_APPLIED = re.compile(r":: Application submitted: (?P<company>.+?)['’]s (?P<role>.+)$", re.I)

# Gmail search query that limits sync to likely job mail (sync never reads the rest of the inbox).
JOB_QUERY = (
    "(from:(" + " OR ".join(PLATFORM_DOMAINS + JOB_BOARD_DOMAINS) + ") OR subject:(application OR applying OR "
    'applied OR interview OR assessment OR "coding test" OR "online test" OR offer OR shortlisted OR '
    '"next steps" OR candidature OR "job alert" OR "jobs for you" OR "your profile" OR opportunity OR '
    '"new jobs" OR "jobs matching" OR "matching jobs" OR "recommended jobs" OR "job recommendations" OR '
    '"saved search" OR "new openings")) -in:chats -from:(' + " OR ".join(NOISE_SENDERS) + ")"
)


def domain_of(email_addr: str) -> str:
    return email_addr.rsplit("@", 1)[-1].lower() if "@" in email_addr else ""


def from_any(domain: str, domains: tuple[str, ...]) -> bool:
    """One of these domains, or a subdomain of one."""
    return any(domain == d or domain.endswith("." + d) for d in domains)


@dataclass
class ParsedEmail:
    gmail_id: str
    thread_id: str | None
    from_name: str
    from_email: str
    to: str
    subject: str
    date: datetime
    message_id: str | None
    snippet: str
    text: str
    links: list[str] = field(default_factory=list)
    anchors: list[tuple[str, str, str]] = field(default_factory=list)  # (href, text, text after the link), with their lines

    @property
    def domain(self) -> str:
        return domain_of(self.from_email)

    @cached_property
    def category(self) -> str:
        """What the rules make of it (classify_rules), worked out once."""
        return classify_rules(self)


def _b64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _walk(part: dict, plain: list[str], html: list[str]) -> None:
    mime = (part.get("mimeType") or "").lower()
    data = (part.get("body") or {}).get("data")
    if data and mime == "text/plain":
        plain.append(_b64(data).decode("utf-8", errors="replace"))
    elif data and mime == "text/html":
        html.append(_b64(data).decode("utf-8", errors="replace"))
    for sub in part.get("parts") or []:
        _walk(sub, plain, html)


_TRACKED = re.compile(r"https://[\w.-]+\.awstrack\.me/L0/(https?:%2F%2F[^/]+)/", re.I)


def _direct(href: str) -> str:
    """Where a link goes, without the stop at Amazon's mail service that notes who opened it."""
    tracked = _TRACKED.match(href)
    return unquote(tracked[1]) if tracked else href


def parse_gmail_message(msg: dict) -> ParsedEmail:
    payload = msg.get("payload") or {}
    headers = {h["name"].lower(): h["value"] for h in payload.get("headers", []) if "name" in h}
    name, addr = parseaddr(headers.get("from", ""))
    plain: list[str] = []
    html: list[str] = []
    _walk(payload, plain, html)
    page = "\n".join(html)
    text = "\n".join(plain).strip() or html_to_text(page)
    anchors = [(_direct(href), said, after) for href, said, after in html_anchors(page)]
    links = list(dict.fromkeys(href for href, _, _ in anchors)) or [
        _direct(x) for x in re.findall(r"https?://[^\s<>\"')\]]+", text)[:50]]
    date = parse_iso(int(msg["internalDate"])) if msg.get("internalDate") else None
    return ParsedEmail(
        gmail_id=msg["id"],
        thread_id=msg.get("threadId"),
        from_name=(name or "").strip().strip('"'),
        from_email=(addr or "").lower(),
        to=headers.get("to", ""),
        subject=(headers.get("subject") or "").strip(),
        date=date or utcnow(),
        message_id=headers.get("message-id"),
        snippet=msg.get("snippet") or "",
        text=text[:20000],
        links=links[:60],
        anchors=anchors[:120],
    )


# ------------------------------------------------------------------ rules
_RX = {
    "rejection": re.compile(
        r"unfortunately|regret to inform|not (?:be )?(?:moving|proceeding|progressing) (?:forward|further)|"
        r"decided (?:to (?:move|proceed|pursue)|not to)|will not be (?:moving|proceeding|progressing)|"
        r"not been selected|were not selected|other candidates whose|position has been filled|unable to offer you|"
        r"won't be (?:moving|proceeding)|not a (?:fit|match) (?:at this time|for this)"
    ),
    "offer": re.compile(
        r"offer letter|pleased to (?:extend|offer)|(?:job|employment|internship) offer\b|"
        r"congratulations[^.\n]{0,80}\boffer|delighted to offer|letter of intent"
    ),
    "oa_invite": re.compile(
        r"online assessment|coding (?:assessment|test|challenge|round)|online (?:coding )?test|"
        r"technical assessment|assessment link|test (?:invitation|invite|link)|invited to (?:take|complete) "
        r"(?:an?|the) (?:assessment|test)|complete the (?:assessment|test)|take-home (?:assignment|test)"
    ),
    "interview": re.compile(
        r"(?:invite|invitation|like|love|want|pleased) (?:you )?to (?:an? |the )?(?:interview|call|chat|discussion)|"
        r"schedule (?:an? |your |the )?(?:interview|call|chat)|interview (?:invitation|invite|schedule|slot|"
        r"confirmation|details|is scheduled|has been scheduled)|availability for (?:an? |the )?(?:interview|call)|"
        r"next round|calendar invitation|scheduled (?:an? |your )?interview"
    ),
    "received": re.compile(
        r"thank(?:s| you) for (?:applying|your application|your interest|submitting)|application (?:has been )?"
        r"(?:received|submitted)|we(?:'ve| have) received your application|successfully applied|"
        r"received your (?:application|resume|cv)|application confirmation|you applied (?:to|for)"
    ),
    # The employer needs something more to keep a submitted application going (a form, documents, details).
    "action": re.compile(
        r"action (?:required|needed) (?:on|for) your (?:job )?application|keep your application moving|"
        r"your application is (?:incomplete|on hold until)|(?:provide|submit) (?:a bit |some )?(?:more|additional) "
        r"(?:information|details|documents) (?:for|about|to (?:keep|complete|continue)) your application"
    ),
    "alert_subject": re.compile(
        r"job alert|jobs? for you|recommended jobs|new jobs|jobs matching|matching jobs|jobs you may|top job picks|"
        r"job recommendations|saved search|new openings|\d+\+? (?:new )?jobs?\b|is hiring|are hiring|hiring now"
    ),
    "recruiter": re.compile(
        r"\b(?:role|position|opening|opportunit(?:y|ies)|your profile|your resume|your cv|hiring for)\b"
    ),
}


# Marketing that matched the search on a word like "offer" or "opportunity" ("Save up to ₹500 with your offer").
_PROMO = re.compile(
    r"\b\d{1,3}\s?% off\b|save up to|\bdiscount|\bcoupon|cashback|free trial|\bmonths? free\b|limited[- ]time|"
    r"\bsale\b|subscription|\bpremium\b|webinar|live event|newsletter|mutual funds?|\bsip\b|\binvest",
    re.I,
)
_MARKETING_SENDER = re.compile(r"news|marketing|promo|offers?|deals|communications?|events?|campaign|digest", re.I)
_JOB_WORDS = re.compile(
    r"\b(?:application|applied|applying|apply|interview|assessment|shortlist(?:ed)?|candidat\w*|recruit\w*|hiring|"
    r"position|role|jobs?|internships?|placements?|ppo|ppi|offer letter|resume|cv)\b",
    re.I,
)


def is_noise(e: ParsedEmail) -> bool:
    """Mail the AI needn't read: LinkedIn's account notices and marketing that only matched the search by a word like
    "offer" or "opportunity". Anything the rules read as job mail (an application, test, interview, offer, alert),
    anything from a person, a hiring platform or a job board, and anything naming a job is never noise."""
    if e.from_email in NOISE_SENDERS or from_any(e.domain, NOISE_DOMAINS):
        return True
    marketing = bool(_MARKETING_SENDER.search(e.from_email.split("@")[0]))
    if (is_person(e) and not marketing) or from_any(e.domain, PLATFORM_DOMAINS + JOB_BOARD_DOMAINS):
        return False
    # (the rules read "opportunity" from what looks like a person as a recruiter; a marketing sender isn't one)
    if e.category not in (("other", "recruiter") if marketing else ("other",)):
        return False
    if _JOB_WORDS.search(e.subject):
        return False
    return "unsubscribe" in e.text.lower() and bool(_PROMO.search(e.subject + "\n" + e.text[:2000]))


def is_person(e: ParsedEmail) -> bool:
    local = e.from_email.split("@")[0]
    return not re.search(r"no-?reply|do-?not-?reply|notification|alerts?|jobs?|careers?|talent|recruit|hr\b|info|team|support|mailer|updates?", local) and not from_any(e.domain, PLATFORM_DOMAINS + JOB_BOARD_DOMAINS)


def classify_rules(e: ParsedEmail) -> str:
    subj = e.subject.lower()
    both = subj + "\n" + e.text[:6000].lower()
    if _CAMPUS_OPENING.search(subj):
        return "job_alert"
    if _CAMPUS_APPLIED.search(subj):
        return "application_received"
    if from_any(e.domain, JOB_BOARD_DOMAINS) and (_RX["alert_subject"].search(subj) or "alert" in e.from_email):
        return "job_alert"
    if _RX["rejection"].search(both):
        return "rejection"
    if _RX["offer"].search(both):
        return "offer"
    if from_any(e.domain, ASSESSMENT_DOMAINS) or _RX["oa_invite"].search(both):
        return "oa_invite"
    if _RX["received"].search(subj) or _RX["action"].search(both):
        return "application_received"
    if _RX["interview"].search(both):
        return "interview_invite"
    if _RX["received"].search(both):
        return "application_received"
    if _RX["alert_subject"].search(subj) and not is_person(e):
        return "job_alert"
    if is_person(e) and _RX["recruiter"].search(both):
        return "recruiter"
    return "other"


_NAME_NOISE = re.compile(
    r"\b(careers?|recruit(?:ing|ment|er)?|talent(?: acquisition)?|hiring|jobs?|hr|human resources|team|no-?reply|"
    r"notifications?|"
    r"alerts?|via \w+|people|university|campus|programs?|india)\b",
    re.I,
)
_PLATFORM_NAMES = re.compile(
    r"^(greenhouse|lever|workday|ashby|smartrecruiters|icims|hackerrank|hackerearth|codesignal|codility|mettl|"
    r"linkedin|naukri|indeed|glassdoor|instahyre|wellfound|unstop|internshala|gmail|google calendar)$",
    re.I,
)
_SUBJECT_COMPANY = [
    re.compile(r"^([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})\s+(?:has\s+)?invited\s+you"),
    re.compile(r"(?:applying|application|applied|interest|candidacy|interview)\s+(?:to|at|with)\s+(?:the\s+)?"
               r"(?:.{0,60}?\s(?:role|position|opening)\s+at\s+)?([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})"),
    re.compile(r"\bat\s+([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})\s*(?:[!.|:-]|$)"),
    re.compile(r"^([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})\s*(?:\||-|–|:)\s"),
]


def _clean_company(c: str) -> str | None:
    c = _NAME_NOISE.sub(" ", c)
    c = re.sub(r"\s+", " ", c).strip(" -|:,.!")
    if len(c) < 2 or _PLATFORM_NAMES.match(c) or c.lower() in {"your application", "the", "our", "us", "you"}:
        return None
    return c


def guess_company(e: ParsedEmail) -> str | None:
    if campus := _CAMPUS_APPLIED.search(e.subject):
        return campus["company"]
    for rx in _SUBJECT_COMPANY:
        m = rx.search(e.subject)
        if m:
            c = _clean_company(m.group(1))
            if c:
                return c
    if e.from_name:
        c = _clean_company(e.from_name)
        if c and not is_person(e):
            return c
    d = e.domain
    if d and not from_any(d, PLATFORM_DOMAINS + JOB_BOARD_DOMAINS + PERSONAL_DOMAINS):
        label = d.split(".")[-3] if d.count(".") >= 2 and d.split(".")[-2] in {"co", "com", "ac", "org"} else d.split(".")[-2]
        return label.capitalize()
    return None


_ROLE = re.compile(r"(?:for|as)\s+(?:the\s+|an?\s+)?([A-Z][\w/&+.#, -]{2,60}?)\s+(?:role|position|opening|internship)", re.I)


_NOT_A_ROLE = {"following", "above", "below", "same", "said", "this", "that", "your", "our", "open", "new"}


def guess_role(e: ParsedEmail) -> str | None:
    if campus := _CAMPUS_APPLIED.search(e.subject) or _CAMPUS_OPENING.search(e.subject):
        return campus["role"]
    for text in (e.subject, e.text[:2000]):
        for m in _ROLE.finditer(text):
            role = m.group(1).strip()
            if role.lower() not in _NOT_A_ROLE:  # "for the following position: ..." names no role here
                return role
    return None


def assessment_link(e: ParsedEmail) -> str | None:
    for link in e.links:
        host = link.split("/")[2].lower() if link.count("/") >= 2 else ""
        if from_any(host, ASSESSMENT_DOMAINS):
            return link
    return None


# ------------------------------------------------------------------ job-alert digests without AI
_JOB_LINK = re.compile(
    r"linkedin\.com/(?:comm/)?jobs/view/|naukri\.com/job-listings|indeed\.com/(?:rc/clk|viewjob|pagead/clk|m/viewjob)|"
    r"glassdoor\.(?:com|co\.in)/(?:partner/joblisting|job-listing|Job/)|internshala\.com/(?:internship|job)/detail/|"
    r"unstop\.com/(?:jobs|internships|o)/|instahyre\.com/(?:job-|candidate/opportunities)|cutshort\.io/job/|"
    r"wellfound\.com/(?:jobs|l)/|foundit\.in/job/|hirist\.(?:tech|com)/j/|iimjobs\.com/j/|peerlist\.io/[^/]+/jobs?/|"
    r"amazon\.jobs/[a-z-]+/jobs/|myworkdayjobs\.com/.+/job/|smartrecruiters\.com/[^/]+/\d|careers\.microsoft\.com/.*job|"
    r"google\.com/about/careers/applications/jobs/results/\d",
    re.I,
)
_NOT_A_TITLE = re.compile(
    r"^(?:view|see|apply|show|more|all|search|unsubscribe|manage|update|edit|similar|save|easy apply|jobs? for you|"
    r"get the app|download|learn more|sign in|log in|help|privacy|terms)\b",
    re.I,
)


def alert_postings_rules(e: ParsedEmail) -> list[dict]:
    """Pull job links out of a job-alert email: the link text is the title; company and city follow it, after the link or on
    its second line. An opening from your placement cell is one job, and the email is its description."""
    if campus := _CAMPUS_OPENING.search(e.subject):
        link = next((x for x in e.links if "joinsuperset.com/students/jobprofiles" in x), None)
        return [{"title": campus["role"], "company": campus["company"], "location": "", "url": link, "description": e.text}]
    out: list[dict] = []
    seen: set[str] = set()
    for href, text, tail in e.anchors:
        if not _JOB_LINK.search(href):
            continue
        said = text.splitlines()
        if len(said) < 2 or " · " not in said[1]:  # LinkedIn's "jobs-noreply" emails have all of a job in its link: title, "Company · City"
            said = [" ".join(said)]
        title = said[0].strip(" -|·•")
        if not (4 <= len(title) <= 120) or _NOT_A_TITLE.match(title) or not re.search(r"[A-Za-z]{3}", title):
            continue
        # The same job often appears twice (logo and title) with different tracking parameters. LinkedIn and Naukri
        # put the job id in the path; Indeed and Glassdoor click links carry it in the query, so keep that.
        parts = urlsplit(href)
        key = (parts.netloc + parts.path) if re.search(r"\d{4,}", parts.path) else href.split("#")[0]
        if key in seen:
            continue
        seen.add(key)
        if re.search(r"(?:^|\.)linkedin\.com$", parts.netloc, re.I) and re.search(r"/jobs/view/\d+", parts.path):
            href = f"https://www.linkedin.com{parts.path}"  # the job itself, without the tracking that ties it to you
        lines = [ln.strip(" -|·•") for ln in (*said[1:], *tail.splitlines()) if ln.strip(" -|·•")]
        company, location = "", ""
        if lines:
            first = re.split(r"\s+[·•|]\s+", lines[0], maxsplit=1)
            company = first[0] if len(first[0]) <= 80 else ""
            if len(first) > 1:
                location = first[1]
        if not location:
            location = next((ln for ln in lines[1:3] if is_indian(ln) or "remote" in ln.lower()), "")
        out.append({"title": title, "company": company, "location": location[:200], "url": href})
    return out[:30]
