"""Pages about jobs: whose page one is, which of its links leads to the job itself, and whether it says the job is closed.

Many jobs reach the app through a page that only lists them: a job board, or one of the blogs for freshers that Google for
Jobs shows. The job itself is on the company's own site, or on the hiring platform the company uses. Two parts of the app
get from the one to the other: services/originals.py, when you open such a job, and the form-filling browser (autofill/),
which has to reach the form and must never type your details into somebody else's boxes.

It's all worked out from addresses and words that were read already, so nothing here needs a network or a browser. When in
doubt the answer is None or False: a wrong link would send you, and the checks that follow a job, to another job.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from .blocked_sites import never_read
from .textutil import norm_company, norm_text

# ------------------------------------------------------------------ addresses
# Parts of a link that only say where you came from.
_TRACKING = re.compile(
    r"^(?:utm_\w+|gclid|fbclid|msclkid|mc_[ce]id|_hs\w+|trk\w*|tracking\w*|ref(?:id|errer)?|src|source|gh_src|lever-\w+)$", re.I)


def _inside(fragment: str) -> str:
    """What a link's fragment adds to it: "#/jobs/12" is a page, "#apply" a spot on one."""
    return fragment if re.search(r"[/\d]", fragment) else ""


def whole_link(url: str) -> tuple[str, list[tuple[str, str]], str]:
    """What a link opens: the page, what tells it apart, and the place in it. Without tracking, to hold against another's."""
    parts = urlsplit(url)
    page = f"{(parts.hostname or '').removeprefix('www.')}{parts.path}".rstrip("/").lower()
    return page, sorted((k.lower(), v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)), _inside(parts.fragment)


def same_link(a: str | None, b: str | None) -> bool:
    """Whether two links open the same page, whatever tracking they carry. For links from any site: url_key (postings.py)
    keeps only the job-id parameters it knows, so two jobs on a site that names them another way (Taleo's ?job=, a page
    after the #) would look like one."""
    return bool(a and b) and whole_link(a or "") == whole_link(b or "")


def posting_address(url: str) -> str:
    """The job's own page behind a link to its application form: without the last step (/apply) and the tracking."""
    parts = urlsplit(url)
    path = re.sub(r"/(?:apply|application|job/login|login)/?$", "", parts.path)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)])
    return urlunsplit((parts.scheme, parts.netloc, path, query, _inside(parts.fragment)))


def host_of(url: str | None) -> str:
    return (urlsplit(url or "").hostname or "").lower().removeprefix("www.")


def _on(host: str, sites: Iterable[str]) -> bool:
    return any(host == site or host.endswith("." + site) for site in sites)


# ------------------------------------------------------------------ whose page it is
CAMPUS = ("joinsuperset.com",)  # Kush's placement cell
# Forms that small companies take applications with, and campus drives. One form can be for several jobs.
FORMS = (*CAMPUS, "forms.gle", "forms.office.com", "typeform.com", "tally.so", "jotform.com")
# Where companies take applications: hiring platforms, and such forms.
PLATFORMS = (
    "greenhouse.io", "lever.co", "ashbyhq.com", "smartrecruiters.com", "workable.com", "recruitee.com", "personio.de",
    "personio.com", "breezy.hr", "teamtailor.com", "rippling.com", "myworkdayjobs.com", "myworkdaysite.com", "eightfold.ai",
    "oraclecloud.com", "icims.com", "taleo.net", "successfactors.com", "successfactors.eu", "sapsf.com", "sapsf.eu",
    "jobvite.com", "bamboohr.com", "zohorecruit.com", "zohorecruit.in", "zohorecruit.eu", "keka.com", "darwinbox.in",
    "darwinbox.com", "freshteam.com", "phenompeople.com", "avature.net", "ultipro.com", "dayforcehcm.com", "applytojob.com",
    "paylocity.com", "workforcenow.adp.com", "pinpointhq.com", "jobs.gem.com", "kula.ai", "turbohire.co", "peoplestrong.com",
    *FORMS,
)
# Sites that list other companies' jobs, and that Google sometimes names as the employer ("Freshers Dunia is hiring").
LISTINGS = ("freshersdunia.in", "freshershunt.in", "freshersbridge.in", "fresheroffcampus.com", "offcampusjobs4u.com", "careergemfreshers.org",
            "jobinsider.in", "yohire.in", "talentd.in", "careersat.tech", "thejobcompany.co.in", "myinternships.in", "joblaggayi.in",
            "hiredoor.in", "iitjobs.com", "mailermen.com")
# Endings with a dot in them: the name before "co.in" is whose the site is.
_SUFFIXES = {f"{a}.{b}" for a in ("co", "com", "net", "org", "ac", "gov", "bank", "firm", "ind", "gen", "res", "edu") for b in
             ("in", "uk", "au", "sg", "my", "br", "jp", "kr", "cn", "hk", "za", "mx", "tr", "nz", "tw", "ae", "id", "ph", "th", "vn", "bd", "lk")}
# First words that many companies share: Bank of America isn't whoever has bank.in.
_COMMON = {"bank", "first", "global", "national", "indian", "state", "general", "united", "american", "new", "data", "digital", "smart",
           "tech", "software", "cloud", "open", "one", "all", "blue", "red", "green", "next", "future", "career", "careers", "job",
           "jobs", "fresher", "freshers", "campus", "off", "client"}
_ENDINGS = {"careers", "jobs", "group", "service", "services", "tech", "technologies", "india", "global", "corp", "inc", "labs",
            "software", "systems", "solutions", "hq", "ai", "digital", "online"}


def _registered(host: str) -> list[str]:
    """The names in an address that somebody had to register: "cisco" of careers.cisco.com, and "barclays" of jobs.barclays, whose
    ending is its own. Anybody can put a company's name before that: cisco.jobs-for-you.in."""
    parts = host.lower().rstrip(".").split(".")
    names = parts[:-2] if ".".join(parts[-2:]) in _SUFFIXES else parts[:-1]
    return [n.replace("-", "") for n in (*names[-1:], parts[-1])]


def is_companys(host: str, company: str | None) -> bool:
    """Whether a site is this company's own, going by its name: careers.cisco.com for Cisco, hcltech.com for HCL Technologies,
    tcs.com for Tata Consultancy Services."""
    words = norm_company(company).split()
    name = "".join(words)
    if len(name) < 2 or _on(host, LISTINGS):
        return False
    initials = "".join(w[0] for w in words)
    first = words[0] if len(words[0]) >= 3 and words[0] not in _COMMON else ""

    def says_so(label: str) -> bool:
        starts = len(label) >= 4 and label not in _COMMON and name.startswith(label)
        ends = len(name) >= 3 and label.startswith(name) and label[len(name):] in _ENDINGS
        return label in (name, first) or (len(initials) >= 3 and label == initials) or starts or ends

    return any(says_so(label) for label in _registered(host) if len(label) > 1)


def is_form(url: str | None) -> bool:
    host = host_of(url)
    return _on(host, FORMS) or (host == "docs.google.com" and urlsplit(url or "").path.startswith("/forms/"))


def anybodys_form(url: str | None) -> bool:
    """A form that anybody can make, such as a Google form, or a site to put one on: nothing about it says whose it is. Ask this
    before is_companys, for which docs.google.com and sites.google.com are Google's own."""
    host = host_of(url)
    return host == "sites.google.com" or (is_form(url) and not _on(host, CAMPUS))


def only_lists(url: str | None) -> bool:
    """A site that lists other companies' jobs."""
    return _on(host_of(url), LISTINGS)


def is_platform(url: str | None) -> bool:
    return _on(host_of(url), PLATFORMS) or is_form(url)


def takes_applications(url: str | None, company: str | None) -> bool:
    """Whether a page is the company's own or its hiring platform's: where an application form is what it seems. For a form that
    anybody can make, that depends on who leads there (anybodys_form)."""
    return is_platform(url) or is_companys(host_of(url), company)


# ------------------------------------------------------------------ whether something is about this job
_SMALL_WORDS = {"and", "of", "for", "the", "to", "in", "on", "at", "a", "an", "with", "or", "is", "are", "by", "from", "as", "be"}
# What a listing adds to a job's title: "Stripe Recruitment 2027: Software Engineer – Apply Now".
_DECORATION = {"job", "jobs", "hiring", "recruitment", "drive", "off", "campus", "career", "careers", "fresher", "freshers", "apply",
               "now", "online", "india", "role", "roles", "opening", "openings", "vacancy", "batch", "position", "official", "link"}
_SHORT_FOR = {"sw": "software", "hw": "hardware", "engr": "engineer", "sr": "senior", "jr": "junior"}


def _words(text: str | None) -> set[str]:
    split = re.sub(r"(?<=[a-z])(?=[A-Z])|[_/\-]", " ", unquote(text or ""))
    return {_SHORT_FOR.get(w, w) for w in norm_text(split).split()
            if w not in _SMALL_WORDS and w not in _DECORATION and not re.fullmatch(r"20\d\d|\d", w)}


def likeness(text: str | None, role: str | None, company: str | None = None) -> float:
    """How much of a job's title is in a heading, a link's words or an address: from 0 to 1. The company's name doesn't
    count, since it's in every one of its links."""
    named = _words(company)
    want = _words(role) - named
    return len(want & (_words(text) - named)) / len(want) if want else 0.0


def is_titled(text: str | None, role: str | None, company: str | None = None) -> bool:
    """Whether a heading is this job's title, and not a longer one with the same words in it: "Senior Software Development
    Engineer" isn't the Software Engineer next to it."""
    named = _words(company)
    want, have = _words(role) - named, _words(text) - named
    return bool(want & have) and len(want & have) / len(want | have) >= 0.6


def without_tracking(url: str) -> str:
    """What an address opens: its path, query and page, without where you came from ("utm_source=google_jobs_apply")."""
    path, query, inside = whole_link(url)
    return f"{path}?{urlencode(query)}#{inside}"


# A number that isn't a year (or any number after /job/), a code, or a long run of letters and digits.
_ID = re.compile(r"(?<!\d)(?!20[0-3]\d(?!\d))\d{4,}|/(?:jobs?|openings?|positions?|vacanc(?:y|ies))/\d+\b"
                 r"|[0-9a-f]{8}-[0-9a-f]{4}-|(?=\w*\d)(?=\w*[a-z])\w{16,}", re.I)
_NO_JOB = re.compile(r"privacy|terms|cookie|policy|unsubscribe|\.(?:pdf|docx?|png|jpe?g|svg|zip)$|/(?:blog|news|press)/", re.I)


def is_a_posting(url: str, role: str | None = None, company: str | None = None) -> bool:
    """Whether an address leads to one job, not to a list of them or a careers home page: it carries a number or a code, or
    most of the job's title."""
    parts = urlsplit(url)
    if _NO_JOB.search(parts.path):
        return False
    last = parts.path.rstrip("/").rsplit("/", 1)[-1]
    return bool(_ID.search(" ".join((parts.path, parts.query, parts.fragment)))) or likeness(last, role, company) >= 0.6


# ------------------------------------------------------------------ the link to the job itself
@dataclass(frozen=True)
class Link:
    url: str
    text: str = ""
    near: str = ""  # the words just before it: "Apply Link:" for one that itself says "Click here"


_LEADS_ON = re.compile(
    r"\bappl(?:y|ication|ying)\b|\bofficial\b|\bcareers?\b|\bregister\b|\bclick here\b|\bjob (?:page|post(?:ing)?|link)\b", re.I)


@dataclass(frozen=True)
class _Found:
    url: str
    like: float  # how much of the job's title its address or its words carry
    says: bool  # it's put as the way to apply
    named: bool  # it's this company's, by its address or its words

    @property
    def rank(self) -> tuple[float, bool, bool]:
        return round(self.like, 1), self.says, self.named


def _looked_at(link: Link, company: str | None, role: str | None) -> _Found:
    parts, name = urlsplit(link.url), "".join(norm_company(company).split())
    squashed = re.sub(r"[^a-z0-9]", "", (link.url + link.text).lower())
    return _Found(
        link.url,
        # Not its query: "?keyword=intern" is what somebody searched for.
        like=max(likeness(parts.path + parts.fragment, role, company), likeness(link.text, role, company)),
        says=bool(_LEADS_ON.search(link.text) or _LEADS_ON.search(link.near[-60:])),
        named=is_companys(host_of(link.url), company) or (len(name) >= 3 and name in squashed))


def elsewhere(links: Iterable[Link], here: str) -> list[Link]:
    """The links that leave this site, for one that may be opened by a program."""
    out = []
    for link in links:
        host = host_of(link.url)
        if link.url.startswith(("http://", "https://")) and host != host_of(here) and not never_read(host):
            out.append(link)
    return out


def way_to_posting(links: Iterable[Link], here: str, company: str | None, role: str | None) -> str | None:
    """The address of the job on the company's own site or hiring platform, among the links of a page that lists the job.
    None when there isn't one, or when several lead to different jobs and nothing says which is this one."""
    best: list[_Found] = []
    for link in elsewhere(links, here):
        if takes_applications(link.url, company) and is_a_posting(link.url, role, company):
            found = _looked_at(link, company, role)
            twice = next((f for f in best if same_link(f.url, found.url)), None)
            if twice is None or found.rank > twice.rank:
                best = [f for f in best if f is not twice] + [found]
    best.sort(key=lambda f: f.rank, reverse=True)
    if not best or (len(best) > 1 and best[1].rank == best[0].rank):
        return None
    first = best[0]
    # It names the job; or the page sends applicants there, and it's this company's or the only one there is.
    return first.url if first.like >= 0.5 or (first.says and (first.named or len(best) == 1)) else None


# ------------------------------------------------------------------ whether it's closed
_CLOSED = re.compile(
    r"no longer (?:accepting (?:any )?(?:applications|applicants|candidates|responses)|available|open|active|posted|exists?)"
    r"|(?:job|position|role|vacancy|posting|requisition|opportunity) (?:has been|was|is) (?:filled|closed|removed|taken down)"
    r"|(?:job|position|posting|requisition|listing) (?:has |is )?expired"
    r"|(?:job|position|role|page) (?:was |is )?not found|page (?:you(?:'re| are) looking for )?(?:can(?:'|’)?t|cannot|could not) be found"
    r"|(?:job|position|page) you(?:(?:'|’)re| are|(?:'|’)ve| have)? (?:looking for|requested|selected) "
    r"(?:is not available|isn(?:'|’)t available|does(?: not|n(?:'|’)t) exist)"
    r"|(?:applications?|deadline)(?: for this (?:job|position|role))?(?: are| is| have| has)?(?: now)? (?:closed|passed)\b",
    re.I)
OPENING = 1200  # how far down a page such words are about the job: further down, a description may use them about something else


def says_closed(headings: str, text: str) -> bool:
    """A job page that says, in its title, headings or opening lines, that the job is closed: "This job is no longer accepting
    applications", "Position has been filled", "Page not found". Sites often keep such a page up as if nothing had changed."""
    return bool(_CLOSED.search(f"{headings} {text[:OPENING]}"))
