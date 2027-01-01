"""Whether two listings are the same job, and one card for all the listings of one.

Google finds the same opening on a job blog, a job board and the company's own site, each with its own title and its own idea of
the place. The copies are put under one of them, the job's card: they leave your lists but stay stored, and the card links to
each. You can say that one is a job of its own.

A listing made from a template is no job's (mark_templates): it's on a card of its own, says so, and scores low.

Two listings are the same job when the company, the title and the place say so and nothing speaks against it. A title's numbers,
its level and "software" or "hardware" count: "Data Scientist (1-3 Years)" isn't the one for 1-5 years, and Qualcomm's Associate
Engineer isn't its Engineer, though both have the same description. The text can only confirm or contradict: the openings of one
company share whole paragraphs. A company's own list is taken at its word: two openings on it are two jobs, and a listing that
fits both is left alone. Only one ad that it has put up several times, word for word, is one job with several openings. (Some
companies have two lists, on Workday and on Eightfold, with the same jobs on both.) When in doubt you see one job twice, rather than
one job less.

Tried on 28 Dec 2026 on the 255 pairs of open jobs that looked alike, and on 26,394 pairs of openings from companies' own lists, which
are different by definition: with one side as a job blog would have it, up to 83 looked the same (docs/project-log.md)."""

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from functools import cached_property
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..job_pages import host_of, is_a_posting, is_form, takes_applications, whole_link
from ..models import JobPosting, User
from ..textutil import norm_company, norm_text
from ..user_settings import Preferences
from .filters import (
    NCR,
    canon_place,
    cities_in,
    fits_search,
    last_confirmed,
    listed_on,
    only_the_country,
    origin_of,
    outside_cities,
)
from .matching import worth_keeping
from .pay import gives_way, is_a_guess, said_by, surely_stated
from .sources import site_of

COPY = "copy"  # the status of a listing whose job has a card already: same_as says which

# ------------------------------------------------------------------ what a title says
_SPELLED = {"sw": "software", "hw": "hardware", "engr": "engineer", "engineering": "engineer", "engineers": "engineer", "developers": "developer",
            "sr": "senior", "jr": "junior", "sde": "software development engineer", "genai": "gen ai", "ml": "machine learning",
            "al": "ai",  # with a small L, as a job on LinkedIn had it
            "fullstack": "full stack", "backend": "back end", "frontend": "front end", "interns": "intern", "internship": "intern",
            "freshers": "fresher", "i": "1", "ii": "2", "iii": "3"}
# Words an advert adds, or that join others. Not "campus", "fresher" or "graduate": they say who it's for.
_NOISE = {"and", "of", "for", "the", "to", "in", "on", "at", "a", "an", "with", "or", "is", "are", "by", "from", "as", "job", "jobs", "hiring",
          "urgent", "opening", "openings", "vacancy", "position", "role", "apply", "now", "online", "india", "required", "needed", "wanted",
          "onsite", "wfo", "work", "office", "career", "careers"}
_CAMPUS = {"campus", "graduate", "fresher", "trainee", "intern", "apprentice", "class", "batch"}  # such a title names a year or leaves it out
_YEAR = re.compile(r"20[2-4]\d")
_PARTS = re.compile(r"[,;|:()\[\]–—]| - |\bat\b")
# What a company's full name adds to it, as a part of a title: "Software Developer, ION Group, India". No more than this: the
# "Acme HR" of "Intern, Acme HR" is a department, and a "Group Product Manager" isn't a Product Manager.
_IN_FULL = r"(?: (?:group|ltd|limited|pvt|private|inc|llc|corp|corporation|plc|gmbh|co))+"


def _title(title: str | None, company: str | None, location: str | None) -> tuple[frozenset[str], frozenset[str]]:
    """The words of a title that say which job it is, and the years in it."""
    firm = norm_company(company)
    said = " ".join(part for part in _PARTS.split(title or "") if not (firm and re.fullmatch(re.escape(firm) + _IN_FULL, norm_text(part))))
    split = re.sub(r"(?<=[a-z])(?=[A-Z][a-z])|[_/\-]", " ", said)
    places = {w for city in cities_in(f"{title} {location}") for w in city.split()}
    words = {part for w in norm_text(split).split() for part in _SPELLED.get(w, w).split()}
    years = frozenset(w for w in words if _YEAR.fullmatch(w))
    return frozenset(words - years - _NOISE - set(firm.split()) - places), years


# ------------------------------------------------------------------ one listing
_LEGAL = re.compile(r"\b(?:ag|se|sa|nv|llp|as|ab|oy|spa|kg|bv)\b")
_NOBODY = re.compile(r"\b(?:confidential|undisclosed|unknown|client of)\b")  # no name to tell companies apart by
_OTHERS = re.compile(r"\+\s*\d+ others?", re.I)  # Google's "Hyderabad, Telangana (+5 others)"
_PLACE_LINE = re.compile(r"\blocations?\b[^\n:–|-]{0,25}[:–|-]+\s*([^\n]{0,160})", re.I)  # "Job Location : Hyderabad / Bangalore / Noida"
_RADANCY = re.compile(r"^/job/[^/]+/[^/]+/\d+/(\d+)")  # /job/city/title/<the company's number>/<the job's>
_UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.I)
_SAID = re.compile(r"\b(?:job|req(?:uisition)?|posting)\s*(?:id|no|number|code|#)\.?\s*[:#-]?\s*(?:jr|req|r)?[-_]?(\d{5,10})\b", re.I)
ENOUGH = 80  # runs of words: with fewer, a text is a company's first paragraph, and that's in all of its openings


def _numbers(words: str) -> list[str]:
    """The numbers in part of an address: "R0099945" has one, a code such as "7b352691" or "99727C198A" none."""
    return [m[1] for word in re.split(r"[^A-Za-z0-9]+", words) if (m := re.fullmatch(r"[A-Za-z]*(\d{5,})[A-Za-z]*", word))]


def number_in(url: str | None) -> str | None:
    """The number a company gave an opening, from its posting's address: "2031250" of .../Software-Engineer_2031250-1 (Workday) and of
    .../job/CISCISGLOBAL2031250EXTERNALENGLOBAL (the same job on Cisco's own page)."""
    path = _UUID.sub("", re.sub(r"/apply/?$", "", urlsplit(url or "").path)).rstrip("/")
    if radancy := _RADANCY.match(path):
        return radancy[1]
    last = path.rsplit("/", 1)[-1]
    if ".myworkday" in (url or "") and "_" in last:
        last = re.sub(r"(?<=\d{4})-\d{1,2}$", "", last.rsplit("_", 1)[-1])  # its own "-1" for the job in another place
        found = [re.sub(r"\D", "", last)]
    else:
        found = _numbers(last) or _numbers(path)
    return (found[0].lstrip("0") or None) if len(found) == 1 else None


@dataclass(frozen=True, eq=False)
class Listing:
    """What a stored job says about which job it is, worked out once however many others it's held against."""

    p: JobPosting

    @cached_property
    def firm(self) -> str:
        name = " ".join(_LEGAL.sub(" ", norm_company(self.p.company)).split())
        return "" if _NOBODY.search(name) else name

    @cached_property
    def title(self) -> tuple[frozenset[str], frozenset[str]]:
        return _title(self.p.title, self.p.company, self.p.location)

    @cached_property
    def name(self) -> tuple[str, str]:
        """Its title and place, as they stand there."""
        return norm_text(self.p.title), norm_text(self.p.location)

    @cached_property
    def cities(self) -> frozenset[str]:
        """Where it says it is. A site names one city, and another site another, of a job whose text names four."""
        said = " / ".join(_PLACE_LINE.findall(self.p.description or ""))
        return (cities_in(self.p.location) or cities_in(self.p.title)) | cities_in(said)

    @cached_property
    def anywhere(self) -> bool:
        """It names no place, or only the country."""
        place = canon_place(self.p.location or "")
        return not self.cities and (not place.strip() or "remote" in place or only_the_country(place))

    @cached_property
    def own(self) -> str | None:
        """The company's own posting, when that's known."""
        url = self.p.twin_url or (self.p.url if takes_applications(self.p.url, self.p.company) else None)
        return url if url and is_a_posting(url, self.p.title, self.p.company) else None

    @cached_property
    def address(self) -> tuple[str, tuple] | None:
        """The site and the link of the company's own posting, to hold against another's. None for a form: one can be for several jobs."""
        return (host_of(self.own), whole_link(self.own)) if self.own and not is_form(self.own) else None

    @cached_property
    def number(self) -> str | None:
        """The number the company gave the opening: in its posting's address, or said in the text ("job ID 2016168")."""
        said = set(_SAID.findall(self.p.description or ""))
        return number_in(self.own) or (said.pop().lstrip("0") if len(said) == 1 else None)

    @cached_property
    def text(self) -> frozenset[int]:
        """The runs of four words in its description, a number for each."""
        w = re.findall(r"[a-z0-9]+", (self.p.description or "").lower())
        return frozenset(map(hash, zip(w, w[1:], w[2:], w[3:], strict=False)))

    @cached_property
    def by_company(self) -> bool:
        """From a company's own list of openings."""
        return origin_of(self.p.source) == "company"

    @property
    def card(self) -> int:
        """The card it's on."""
        return self.p.same_as or self.p.id


# ------------------------------------------------------------------ two of them
def _firms(a: Listing, b: Listing) -> Literal["same", "part"] | None:
    """"part": one name goes on where the other ends. That can be the same company (Adobe Systems) or another (Siemens Energy)."""
    x, y = sorted((a.firm, b.firm), key=len)
    if not x:
        return None
    if x == y or x.replace(" ", "") == y.replace(" ", ""):
        return "same"
    return "part" if len(x) >= 4 and y.startswith(x + " ") else None


def _titles_agree(a: Listing, b: Listing) -> bool:
    (words, years), (words2, years2) = a.title, b.title
    if not words or words != words2:
        return False
    return years == years2 or (not (years and years2) and bool(words & _CAMPUS))


def _places(a: Listing, b: Listing) -> Literal["same", "near", "apart"]:
    """"same": a city both name, or nothing against it. "near": both around Delhi, which Google calls New Delhi, or in a place that
    isn't a city the app knows ("Sanand, Gujarat")."""
    if a.anywhere or b.anywhere or a.cities & b.cities:
        return "same"
    here, there = (set(norm_text(x.p.location).split()) for x in (a, b))
    if not (a.cities and b.cities) and (here <= there or there <= here):  # "Karnataka" can be any city in it
        return "same"
    if not (a.by_company or b.by_company) and _OTHERS.search(f"{a.p.location} {b.p.location}"):
        return "same"  # but the places Google adds up can be several openings on the company's list
    unknown = not a.cities or not b.cities
    return "near" if unknown or (any(c in NCR for c in a.cities) and any(c in NCR for c in b.cities)) else "apart"


def _texts(a: Listing, b: Listing) -> Literal["agree", "differ", "silent"]:
    """What the descriptions say about it. A site that took over the company's text has nearly all of it, and what the openings of
    one company have in common is less. Texts with nothing in common are two jobs (a recruiter's, say), except for a campus
    drive, which every blog writes up in its own words."""
    least = min(len(a.text), len(b.text))
    if least < ENOUGH:
        return "silent"
    shared = len(a.text & b.text) / least
    if shared >= 0.8:
        return "agree"
    return "silent" if shared < 0.1 and a.title[0] & b.title[0] & _CAMPUS else "differ"


def _one_posting(a: Listing, b: Listing) -> bool | None:
    """What the company's own postings say about it, where both are known. None when they don't tell: a form can be for several."""
    if a.address is None or b.address is None:
        return None
    if a.address == b.address:
        return True
    return False if a.address[0] == b.address[0] and (a.number is None or a.number != b.number) else None


def _one_ad(a: Listing, b: Listing) -> bool:
    """Whether a company has put one ad up twice: with the same title and place and, word for word, the same text. For somebody who applies that's one
    job. Nearly the same isn't enough: of Bosch's three for "Application Engineering ADAS" two ask for 3 years and one for 5. Nor is a short text."""
    return a.name == b.name and len(a.text) >= ENOUGH and a.text == b.text and _firms(a, b) == "same"


def same_job(a: Listing, b: Listing) -> bool:
    """Whether two listings are the same job."""
    if _one_ad(a, b):
        return True
    if (told := _one_posting(a, b)) is not None:
        return told
    firms = _firms(a, b)
    if firms is None or not _titles_agree(a, b):
        return False
    if a.number and b.number and len(a.number) == len(b.number) and a.number != b.number:
        return False  # numbers of one kind: another opening of the same name
    where, said = _places(a, b), _texts(a, b)
    if where == "apart" or said == "differ":
        return False
    return said == "agree" or (firms == "same" and where == "same")


def _proven(a: Listing, b: Listing) -> bool:
    """That two listings are the same job by more than a title and a place: one posting, one number or one text."""
    return bool(_one_posting(a, b)) or bool(a.number and a.number == b.number) or _texts(a, b) == "agree"


# ------------------------------------------------------------------ one text for many companies
COMPANIES, ONE_TEXT = 3, 0.6


def mark_templates(listings: Iterable[Listing]) -> None:
    """Note which listings are made from a template (same_text): their site shows the same text for three companies or more, each
    time with that company's name in it. On 28 Dec 2026 myinternships.in had such a page for seven companies on Kush's list, and
    Apply led to the company's general careers page. They shared 70 to 81% of their text, and no two others on one site more than
    37%. Recruiters who share one client's advert don't have their own names in it, and an alert email is never one: a placement
    cell writes all of its emails alike."""
    on_site: dict[str, list[Listing]] = defaultdict(list)
    for x in listings:
        x.p.same_text = None
        site = listed_on(x.p) if x.firm and origin_of(x.p.source) == "boards" else None
        if site and len(x.text) >= ENOUGH and x.firm in norm_text(x.p.description):
            on_site[site].append(x)
    for some in on_site.values():
        for x in some:
            firms = [x]
            for y in some:
                if len(x.text & y.text) >= ONE_TEXT * min(len(x.text), len(y.text)) and all(_firms(y, f) is None for f in firms):
                    firms.append(y)
            if len(firms) >= COMPANIES:
                x.p.same_text = len(firms)


# ------------------------------------------------------------------ all of them: which belong together
Job = list[Listing]
LINGERS = timedelta(days=30)  # how long other sites go on listing a job that is over
ONE_CHECK = timedelta(hours=1)  # a check notes what's listed some minutes before it closes what isn't


def _over(x: Listing) -> bool:
    return x.p.status == "dismissed" or x.p.closed_at is not None


def _is_news(new: Listing, old: Listing) -> bool:
    """Whether a listing stays on your lists beside one of the same job that is over: closed, or dismissed by you."""
    p, found, seen = old.p, new.p.fetched_at, last_confirmed(new.p) or new.p.fetched_at
    if not _over(old) or _over(new):
        return False
    if p.closed_at and p.closed_by != "you" and new.by_company and seen > p.closed_at - ONE_CHECK:
        return True  # the company itself goes on listing it
    if new.card == old.card:
        return False
    if p.status == "dismissed" and (p.dismissed_at is None or found <= p.dismissed_at):
        return True  # it stood beside the one you dismissed, and you left it there
    if found > (p.closed_at or last_confirmed(p) or found) + LINGERS:
        return True  # the next opening of that name
    return bool(p.closed_at or new.by_company) and not _proven(new, old)


def _two_openings(a: Listing, b: Listing) -> bool:
    """Whether the company itself lists them as two: on one list of its own under two numbers (a link can change, and keeps its number), or on two
    lists that don't prove to have the same. One ad put up twice is one."""
    if not (a.by_company and b.by_company) or _one_ad(a, b):
        return False
    return (a.number is None or a.number != b.number) if a.p.source == b.p.source else not _proven(a, b)


def _home(x: Listing, jobs: list[Job]) -> Job | None:
    """The job a listing belongs to: it goes with every listing of it. An open job comes before one that's over. One that fits
    several openings of the company is on none of them, unless one is proven."""
    fits = [job for job in jobs if all(same_job(x, o) and not _two_openings(x, o) and not _is_news(x, o) and not _is_news(o, x) for o in job)]
    fits = [job for job in fits if not any(_over(o) for o in job)] or fits
    proven = [job for job in fits if any(_proven(x, o) for o in job)]
    from_boards = [job for job in fits if not any(o.by_company for o in job)]
    return next((some[0] for some in (proven, fits, from_boards) if len(some) == 1), None)


def _keeps_its_card(x: Listing) -> bool:
    """You've decided something about it or brought it in yourself, or it's closed: it stays where it is, whatever else there is."""
    return x.p.status not in ("new", COPY) or x.p.source == "manual" or x.p.closed_at is not None


def _as_card(x: Listing, prefs: Preferences) -> tuple:
    """How good a card a listing makes: one you've decided on, then the company's own, if it's still on the list, then one that your settings
    show (an old ad's card would hide a new one), one in your cities, and the one that leads furthest, says enough and suits you best. The
    oldest of equals, so that it doesn't change from one check to the next."""
    p = x.p
    return (p.status == "added", p.status == "saved", _keeps_its_card(x), x.by_company, x.by_company and not p.missed, fits_search(p, prefs),
            not outside_cities(p.location, prefs),
            x.own is not None, len(x.text) >= ENOUGH, -1 if p.ai_score is None else p.ai_score, -p.id)


def cards(listings: Iterable[Listing], prefs: Preferences) -> Iterator[Job]:
    """The jobs behind these listings, each with all of its listings, the one that is its card first."""
    by_firm: dict[str, list[Listing]] = defaultdict(list)
    for x in listings:
        # Nobody to compare it with, no opening to speak for, or you said that it's a job of its own.
        if not x.firm or x.p.same_text or x.p.same_as == x.p.id:
            yield [x]
        else:
            by_firm[x.firm.replace(" ", "")[:4]].append(x)
    for some in by_firm.values():
        jobs: list[Job] = []
        # The company's own openings first, then those that say most, so that the others can be held against them.
        for x in sorted(some, key=lambda x: (not x.by_company, x.own is None, len(x.text) < ENOUGH, x.p.id)):
            home = _home(x, jobs)
            if home is None:
                jobs.append([x])
            else:
                home.append(x)
        for job in jobs:
            first, *others = sorted(job, key=lambda x: _as_card(x, prefs), reverse=True)
            yield [first, *(x for x in others if not _keeps_its_card(x))]
            yield from ([x] for x in others if _keeps_its_card(x))


# ------------------------------------------------------------------ on your lists
_REVIEW = ("ai_score", "ai_by", "ai_basis", "ai_summary", "ai_reasons", "ai_gaps")


def _take_over(card: JobPosting, x: Listing, prefs: Preferences) -> None:
    """What a card lacks and another listing of the job has: the company's own posting, which checks can follow, a description, a
    review (a job that had 90 mustn't sink because its card wasn't reviewed yet), and the pay it states or you typed. Seen there,
    it's up."""
    p, taken = x.p, dict(card.taken or {})
    if origin_of(card.source) != "company":  # that one has a posting of its own, and gets its description from there
        if x.own and not card.twin_url and (x.by_company or not takes_applications(card.url, card.company)):
            card.twin_url, taken["twin_url"] = x.own[:1000], p.id
            card.twin_source = p.twin_source or (p.source if x.by_company else site_of(x.own))
        if p.description and not card.description:
            card.description, taken["description"] = p.description, p.id
    one_text = card.description == p.description
    if card.ai_score is None and p.ai_score is not None and (one_text or worth_keeping(p.ai_score, prefs)):
        for name in _REVIEW:
            setattr(card, name, getattr(p, name))
        if not one_text:
            card.ai_basis = None  # the AI hasn't read what the card says: it does when its turn comes
    if p.pay and p.pay.source == "you" and gives_way(card.pay):
        card.pay = p.pay
    elif p.pay and (surely_stated(p.pay) or p.pay.source == "listing") and is_a_guess(card.pay):
        card.pay, taken["pay"] = said_by(p.pay, host_of(p.url)), p.id
    card.taken = taken or None
    card.seen_at = max((t for t in (card.seen_at, last_confirmed(p)) if t), default=None)


def _give_back(card: JobPosting, p: JobPosting) -> None:
    """The reverse, so that a card is judged by what it says itself, and keeps nothing of a listing that is another job."""
    taken = card.taken or {}
    if taken.get("twin_url") == p.id:
        card.twin_url = card.twin_source = None
    if taken.get("description") == p.id and card.description == p.description:
        card.description = None
    if taken.get("pay") == p.id and card.pay and card.pay.source == "listing":
        card.pay = None
    card.taken = {name: whose for name, whose in taken.items() if whose != p.id} or None
    if p.ai_score is not None and (card.ai_score, card.ai_summary) == (p.ai_score, p.ai_summary):
        for name in _REVIEW:
            setattr(card, name, [] if name in ("ai_reasons", "ai_gaps") else None)
    if p.pay and p.pay.source == "you" and card.pay == p.pay:
        card.pay = None


def put_together(db: Session, user: User, prefs: Preferences, found: Iterable[JobPosting] = ()) -> list[JobPosting]:
    """Put the listings of each job under one card. It's worked out anew each time, so a better rule, or a description that came in
    later, also gives a listing that is another job its own card. Saving is the caller's. Returns which of `found`, stored
    just now, are jobs you didn't have."""
    db.flush()
    rows = db.scalars(select(JobPosting).where(JobPosting.user_id == user.id)
                      .execution_options(populate_existing=True)).all()  # what you did during a check counts
    by_id, just_now, news = {p.id: p for p in rows if p.status != "expired"}, {p.id for p in found}, []
    for p in by_id.values():
        if p.status == COPY and p.same_as in by_id:
            _give_back(by_id[p.same_as], p)
    listings = [Listing(p) for p in rows]
    mark_templates(listings)  # by the expired ones too: they say how many companies had the text
    for job in list(cards([x for x in listings if x.p.id in by_id], prefs)):
        first, ids = job[0].p, {x.p.id for x in job}
        if first.status == COPY:
            first.status = "new"
        if first.same_as != first.id:
            first.same_as = None
        for x in job[1:]:
            x.p.status, x.p.same_as = COPY, first.id
            _take_over(first, x, prefs)
        if ids <= just_now:
            news.append(first)
    db.flush()
    return sorted(news, key=lambda p: p.id)


def copies_of(db: Session, jobs: Iterable[JobPosting]) -> dict[int, list[JobPosting]]:
    """The other listings of these jobs, by the id of their card."""
    out: dict[int, list[JobPosting]] = defaultdict(list)
    for p in db.scalars(select(JobPosting).where(JobPosting.status == COPY, JobPosting.same_as.in_([p.id for p in jobs])).order_by(JobPosting.id)):
        out[p.same_as or 0].append(p)
    return out


def card_of(db: Session, p: JobPosting) -> JobPosting:
    """The card a listing is on: itself, for most."""
    return (db.get(JobPosting, p.same_as) if p.status == COPY else None) or p


def set_apart(db: Session, p: JobPosting) -> None:
    """You say that a listing is a job of its own. It stays one: its own id in same_as says that you did."""
    card = card_of(db, p)
    if card is not p:
        _give_back(card, p)
        p.status, p.same_as, p.seen_at = "new", p.id, card.seen_at
