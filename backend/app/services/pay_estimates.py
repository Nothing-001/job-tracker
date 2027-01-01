"""What a job pays when its posting doesn't say: an estimate made from what other jobs in India really pay.

From memory alone the AI knows company pay badly. On 68 jobs whose stated pay was hidden from it (24 Dec) it was typically
32% off; with real figures from other companies beside each job 15 to 18%, and 6% when one was from the same company. So checks
keep every rupee figure they see (postings.keep_stated_pay), and each job is priced next to the ones most like it, or next
to what you know (`enter`). Another estimate never counts as a figure: that would feed the guesses back to themselves.

The companies that pay best say so least. What they paid at your campus (campus.py) is shown with their own jobs for somebody who
starts out, and only with those: beside other companies' jobs it would draw every estimate up to what a campus gets.

The free backups are far worse at this: on the same test Qwen was 53% off and gpt-oss 59%, real figures and all. But shown
Claude's own estimates of the jobs most like it, Qwen landed 13% from Claude's on Kush's list, about as far as Claude is from
itself. So that's what they get, and Claude makes their estimates again once it's back.
"""

import heapq
import logging
import re
from contextlib import suppress
from dataclasses import dataclass, replace
from textwrap import shorten

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ai_models as M
from .. import prompts as P
from ..errors import Invalid
from ..llm import LLM, MAIN_PROVIDERS, LLMError
from ..models import JobPosting, StatedPay, User
from ..textutil import norm_company, norm_text, tokens
from ..user_settings import Preferences, preferences_of
from . import campus
from .filters import ENGINEERING_TITLE
from .fit import is_internship, level_in_years, stated_years
from .listing import on_tab
from .matching import Progress, answered, job_for_ai
from .pay import LAKH, Pay, is_a_guess, make_pay, typed_pay

log = logging.getLogger("uvicorn.error")

BESIDE = 8  # real figures shown to the AI with each job: enough that one odd figure doesn't decide
BATCH = 12  # jobs per AI request
BATCH_SMALL = 5  # when a free backup answers: free tiers cap tokens per request
EARLIER = 6  # of Claude's own estimates, shown to a backup with each job
PER_CHECK = 36  # jobs per check: the rest wait for the next one
ENOUGH = 5  # real figures at a level before they can call an estimate far-fetched
STARTING_OUT = 2  # years of experience, at most, for a job that campus pay says something about


@dataclass
class RealPay:
    """What one job pays in rupees, because its posting says so or you do."""

    company: str
    title: str
    years: int | None  # of experience it states
    internship: bool
    low: float | None  # lakhs a year; None for "up to"
    high: float

    def __post_init__(self) -> None:
        self.maker, self.words = norm_company(self.company), set(tokens(self.title))
        self.level = level_in_years(self.title, self.years)

    @property
    def amount(self) -> str:
        low = "" if self.low == self.high else "up to " if self.low is None else f"{self.low:.3g} to "
        return f"{low}{self.high:.3g} LPA"

    @property
    def middle(self) -> float:
        return self.high if self.low is None else (self.low + self.high) / 2

    def __str__(self) -> str:
        asks = "" if self.years is None else f", asks {self.years} years"
        return f"{self.title} at {self.company}{asks}: {self.amount}"


def _figure(j: JobPosting | StatedPay, pay: Pay) -> RealPay:
    """What a stored job pays, or one that a check only kept the pay of (postings.keep_stated_pay: its title says what it is)."""
    years, text = (stated_years(j.description), j.description) if isinstance(j, JobPosting) else (j.years, None)
    lakhs = LAKH if pay.period == "year" else LAKH / 12
    return RealPay(j.company, j.title, years, is_internship(j.title, text), pay.min and pay.min / lakhs, pay.max / lakhs)


def _by_a_backup(pay: Pay) -> bool:
    """An estimate that a free backup made, while Claude was away."""
    return pay.by not in ("", *MAIN_PROVIDERS)


class RealFigures:
    """Every real figure one account has, read once, then compared with any number of jobs."""

    def __init__(self, db: Session, user: User):
        paid = [(p, p.pay) for p in db.scalars(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.pay.is_not(None))) if p.pay]
        real: list[tuple[JobPosting | StatedPay, Pay]] = [
            (p, pay) for p, pay in paid if pay.source == "you" or (ENGINEERING_TITLE.search(p.title) and (
                pay.source == "posting" or (pay.source == "listing" and "pay" not in (p.taken or {}))))]  # taken: the listing has it
        real += [(kept, kept.pay) for kept in db.scalars(select(StatedPay).where(StatedPay.user_id == user.id))]
        once: dict[tuple, RealPay] = {}  # a job listed in three cities, or stored and kept as well, is one figure
        for j, pay in real:
            if pay.currency == "INR" and pay.period in ("year", "month"):
                f = _figure(j, pay)
                once.setdefault((f.maker, norm_text(j.title), f.low, f.high), f)  # the stored job's, whose text says what it is
        self.all = list(once.values())
        self.by_claude = [_figure(p, pay) for p, pay in paid if pay.source == "ai" and not _by_a_backup(pay)]
        self.campus = campus.paid(user.id)

    def beside(self, p: JobPosting) -> list[RealPay]:
        """The figures most like this job."""
        return self._closest(p, self.all, BESIDE)

    def estimates_beside(self, p: JobPosting) -> list[RealPay]:
        """Claude's estimates of the jobs most like this one."""
        return self._closest(p, self.by_claude, EARLIER)

    def _closest(self, p: JobPosting, among: list[RealPay], most: int) -> list[RealPay]:
        """The same company counts most, then the title's words and the level, which counts half where a posting states no
        years: it could be for anyone."""
        maker, words, level = norm_company(p.company), set(tokens(p.title)), level_in_years(p.title, stated_years(p.description))

        def like(f: RealPay) -> float:
            sure = 0.5 if f.years is None else 1
            return 2 * (f.maker == maker != "") + len(words & f.words) / (len(words | f.words) or 1) + sure / (1 + abs(level - f.level))

        internship = is_internship(p.title, p.description)  # a stipend says nothing about a salary
        return heapq.nlargest(most, (f for f in among if f.internship == internship), key=like)

    def same_company(self, p: JobPosting) -> list[RealPay]:
        return [f for f in self.beside(p) if f.maker == norm_company(p.company) != ""]

    def on_campus(self, p: JobPosting) -> campus.CampusPay | None:
        """What the job's company paid at your campus, when it's a job for somebody who starts out."""
        level = level_in_years(p.title, stated_years(p.description))
        return None if level > STARTING_OUT or is_internship(p.title, p.description) else self.campus.get(norm_company(p.company))

    def unseen(self, p: JobPosting, pay: Pay) -> bool:
        """Whether the job's company is known to pay something that this estimate was made without."""
        there = self.on_campus(p)
        return bool(there and there.said not in pay.note) or (pay.confidence == "low" and bool(self.same_company(p)))

    def far_fetched(self, p: JobPosting, lpa: float) -> bool:
        """Whether an amount is far outside what real jobs at about the same level pay, this company's among them."""
        level = level_in_years(p.title, stated_years(p.description))
        peers = [f.middle for f in self.all if not f.internship and abs(f.level - level) <= 2]
        if len(peers) < ENOUGH or is_internship(p.title, p.description):
            return False
        if there := self.on_campus(p):
            peers.append(there.middle)
        return not min(peers) / 2 <= lpa <= max(peers) * 2


# What a title says besides the job: "(Cx)", "| Noida Onsite", "- Night Shift", ", Municipals".
_ASIDE = re.compile(r"\s*(?:\([^)]*\)|\|.*|\s[-–—]\s.*|,\s.*)")


def _pay(p: JobPosting, guess: M.PayGuess, real: RealFigures) -> Pay | None:
    """The AI's answer as a checked range that says what it was compared with."""
    if not guess.lpa_low or not guess.lpa_high or real.far_fetched(p, (guess.lpa_low + guess.lpa_high) / 2):
        return None
    own, there = real.same_company(p), real.on_campus(p)
    known = "; ".join(f"{shorten(_ASIDE.sub('', f.title), 50, placeholder='…')}, {f.amount}" for f in own[:2])
    beside = [there.said] if there else []  # first: a long note loses its end, and by this one it's known what it was made next to
    if own:
        beside.append(f"{'its' if there else f"{p.company[:40]}'s"} known pay: {known}")
    note = f"AI estimate: {guess.level.strip()[:60] or 'at the level it asks for'}"
    if beside or real.all:
        note += f", next to {' and '.join(beside) or "other companies' known pay"}"
    low, high, period = guess.lpa_low * LAKH, guess.lpa_high * LAKH, "year"
    if is_internship(p.title, p.description):  # shown as a stipend, to the nearest thousand
        low, high, period = round(low / 12, -3), round(high / 12, -3), "month"
    return make_pay(low, high, "INR", period, "ai", "medium" if beside else "low", note)


def _ask(llm: LLM, jobs: list[JobPosting], real: RealFigures, level: str) -> M.PayOut:
    """Claude while it answers, else the backups, who are also shown what Claude made of similar jobs."""
    described = [{**job_for_ai(p), "real_pay": real.beside(p), "campus_pay": real.on_campus(p)} for p in jobs]
    if claude := llm.without_backups():
        with suppress(LLMError):
            return claude.ask(P.BASE_SYSTEM, P.pay_prompt(described, level), M.PayOut, "pay")
    described = [d | {"estimates": real.estimates_beside(p)} for d, p in zip(described, jobs, strict=True)]
    return llm.ask(P.BASE_SYSTEM, P.pay_prompt(described, level), M.PayOut, "pay")


def estimate(db: Session, user: User, llm: LLM, jobs: list[JobPosting], real: RealFigures | None = None) -> int:
    """Ask the AI what these jobs pay, in one request. Returns how many got a believable answer."""
    real = real or RealFigures(db, user)
    out = _ask(llm, jobs, real, preferences_of(db, user).level)
    done = 0
    for p, guess in answered(jobs, out.jobs):
        db.refresh(p, ["pay"])  # you may have entered it meanwhile
        if is_a_guess(p.pay) and (pay := _pay(p, guess, real)):
            p.pay = replace(pay, by=out.by)
            done += 1
    return done


def estimate_waiting(db: Session, user: User, llm: LLM, prefs: Preferences, progress: Progress) -> None:
    """The pay of the jobs you're likely to open: ones you saved, and ones on New that reach your minimum score, best match
    first. An estimate is made again once it's known what the job's company pays, from a posting or your campus, and once Claude
    is back when a backup made it. That can be dozens at once, so jobs without any come first: a notification may name them next."""
    real, claude = RealFigures(db, user), llm.without_backups()

    def wanted(p: JobPosting) -> bool:
        if not p.pay or p.pay.source != "ai":
            return not p.pay
        return bool(claude and _by_a_backup(p.pay)) or real.unseen(p, p.pay)

    listed = [p for p, _ in on_tab(db, user, prefs, "saved").rows if p.closed_at is None]
    listed += [p for p, score in on_tab(db, user, prefs, "new").rows if score >= prefs.min_score]
    jobs = sorted((p for p in listed if wanted(p) and not p.gone), key=lambda p: bool(p.pay))[:PER_CHECK]
    priced = 0
    for batch in llm.batches(jobs, BATCH, BATCH_SMALL):
        progress(f"Estimating the pay of {len(jobs)} jobs", priced, len(jobs))
        priced += len(batch)
        try:
            estimate(db, user, llm, batch, real)
        except LLMError as e:
            log.warning("Estimating pay stopped: %s", e)
            return
        db.commit()


def enter(db: Session, user: User, p: JobPosting, text: str) -> None:
    """What you know a job pays; nothing but you replaces it, and an empty text takes it back. The estimates of the company's
    other jobs go, so that the next check makes them again next to your figure."""
    if p.pay and p.pay.source == "posting":
        raise Invalid("This job's posting states its pay.")
    pay = typed_pay(text)
    if text.strip() and not pay:
        raise Invalid("Write the pay like 18-22 LPA, or 40,000 a month.")
    p.pay = pay
    for other in db.scalars(select(JobPosting).where(JobPosting.user_id == user.id, JobPosting.pay.is_not(None))):
        if other is not p and is_a_guess(other.pay) and norm_company(other.company) == norm_company(p.company) != "":
            other.pay = None
