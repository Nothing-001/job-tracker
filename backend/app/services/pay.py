"""Pay ranges for job postings: what the posting states, or a clearly labelled estimate. A job keeps its Pay as it is (models.PayColumn),
and what one means is asked here: whether it's certain, or an estimate, what takes its place, and how it's written.

Sources, best first:
- "posting": stated by the employer, in the salary field of its own hiring platform or in the posting's text. High confidence, or
  medium when the text itself calls it an estimate.
- "you": what you know a job pays, from campus placements say. High confidence.
- "listing": what a site says that only lists the job, in its salary field (postings.pay_of) or in a listing of its own (same.py),
  while the posting itself doesn't. Medium confidence: such a site can have guessed it, so it lowers no score.
- "adzuna": Adzuna's own prediction for an ad that states no salary. Low confidence.
- "ai": the AI's estimate from what similar jobs really pay (pay_estimates.py). Never more than medium confidence.

Glassdoor, LinkedIn and similar sites offer no salary data to other apps and forbid scraping, so they aren't used.
"""

import re
from dataclasses import asdict, dataclass, replace
from math import floor
from typing import Literal

PERIODS = ("year", "month", "week", "day", "hour")
CONFIDENCE = ("low", "medium", "high")

# Plausible amounts per period; anything outside is a parsing accident (a funding round, a headcount) and dropped.
_BOUNDS = {
    ("INR", "year"): (100_000, 200_000_000),
    ("INR", "month"): (5_000, 2_000_000),
    ("INR", "hour"): (100, 20_000),
    ("USD", "year"): (10_000, 2_000_000),
    ("USD", "month"): (1_000, 200_000),
    ("USD", "hour"): (5, 1_000),
}
_GENERIC_BOUNDS = {"year": (5_000, 5_000_000), "month": (500, 500_000), "week": (100, 100_000),
                   "day": (20, 20_000), "hour": (3, 2_000)}


Source = Literal["posting", "you", "listing", "adzuna", "ai"]
Confidence = Literal["low", "medium", "high"]


@dataclass(frozen=True)
class Pay:
    min: float | None  # None: "up to"
    max: float
    currency: str  # ISO 4217, e.g. INR
    period: str  # year | month | week | day | hour
    source: Source = "posting"
    confidence: Confidence = "high"
    note: str = ""  # where it came from: the stated text, or what an estimate rests on
    by: str = ""  # which AI made an estimate

    def as_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if k != "by" or v}


def make_pay(lo, hi, currency, period, source: Source = "posting", confidence: Confidence = "high", note="", upto=False) -> Pay | None:
    """A sane Pay from loose values, or None. Swaps reversed bounds; a single figure becomes a one-point range,
    except with `upto` ("up to 25 LPA"), which keeps the floor open (min None)."""
    try:
        lo = float(lo) if lo not in (None, "") else None
        hi = float(hi) if hi not in (None, "") else None
    except (TypeError, ValueError):
        return None
    if lo is None and hi is None:
        return None
    lo, hi = (lo if lo is not None else hi), (hi if hi is not None else lo)
    if lo is None or hi is None or lo <= 0 or hi <= 0:
        return None
    if lo > hi:
        lo, hi = hi, lo
    currency = (currency or "").strip().upper()[:3] or "INR"
    if period not in PERIODS:
        return None
    floor, ceil = _BOUNDS.get((currency, period), _GENERIC_BOUNDS[period])
    if lo < floor or hi > ceil or hi > lo * (12 if period == "hour" else 6):  # an hour's pay differs more: "$6-to-$65 per hour"
        return None
    if confidence not in CONFIDENCE:
        confidence = "low"
    return Pay(None if upto else round(lo), round(hi), currency, period, source, confidence, (note or "")[:300])


# Rough figures, only to put pay in different currencies and periods in one order.
_RUPEES = {"INR": 1, "USD": 85, "EUR": 92, "GBP": 108, "SGD": 64, "AED": 23}
_IN_A_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}


def yearly_inr(pay: Pay | None) -> float:
    """A pay as a yearly amount in rupees, roughly, for sorting: the middle of its range, or its top when that's all it states.
    0 when there's none, or none in a currency known here."""
    if not pay:
        return 0.0
    middle = pay.max if pay.min is None else (pay.min + pay.max) / 2
    return float(middle) * _IN_A_YEAR[pay.period] * _RUPEES.get(pay.currency, 0)


def at_most(pay: Pay | None) -> float | None:
    """The most a job pays a year, in lakhs of rupees, stated or estimated. None when that isn't known."""
    return yearly_inr(replace(pay, min=None)) / LAKH or None if pay else None


# ------------------------------------------------------------------ whose figure it is, and how sure
def gives_way(pay: Pay | None) -> bool:
    """Whether what the job's own posting states, or you do, takes this pay's place: there's none, or it's from elsewhere."""
    return not pay or pay.source in ("ai", "listing")


def is_a_guess(pay: Pay | None) -> bool:
    """Whether what a site says that lists the job takes its place, or a new estimate: there's none, or the AI made it."""
    return not pay or pay.source == "ai"


def comes_before(new: Pay, old: Pay | None) -> bool:
    """Whether a pay that was just read takes the place of the one a job has."""
    return gives_way(old) if new.source == "posting" else is_a_guess(old) if new.source == "listing" else not old


def bears_out(text: Pay | None, field: Pay | None) -> bool:
    """Whether a posting's text states what its salary field says: the same top, give or take a tenth. Then the field has it more
    exactly. A text that calls its own figure an estimate bears nothing out."""
    top, other = at_most(text), at_most(field)
    return bool(surely_stated(text) and top and other and abs(top - other) <= other / 10)


def said_by(pay: Pay, site: str | None) -> Pay:
    """The same as the word of a site that lists the job. It can be a guess: jobleads.com had 6 to 9 lakhs for a campus hire at
    Qualcomm, whose text names no pay."""
    where = f"on {site}" if site else "in another listing"
    return replace(pay, source="listing", confidence="medium", note=re.sub(r"^Stated in the (?:posting|ad)\b", f"Stated {where}", pay.note))


def surely_stated(pay: Pay | None) -> bool:
    """Whether the posting itself says so, and doesn't call it an estimate."""
    return bool(pay and pay.source == "posting" and pay.confidence == "high")


def surely_at_most(pay: Pay | None) -> float | None:
    """What a job pays at most when it's certain: its posting states it, or you typed it. None for an estimate, and for what only
    another listing states."""
    return at_most(pay) if pay and pay.confidence == "high" else None


def is_estimate(pay: Pay | None) -> bool:
    """Whether a pay is an estimate, whoever made it: the AI, Adzuna, or the posting when its text calls it one. What another
    listing states isn't certain either, but it's no estimate."""
    return bool(pay and pay.confidence != "high" and pay.source != "listing")


# ------------------------------------------------------------------ how it's written, on the website and in notifications
_SIGN = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "SGD": "S$"}


def amount_of(pay: Pay) -> str:
    """The amount: "₹18–24 LPA", "₹40k–60k/month", "up to $150k/yr"."""
    inr, yearly = pay.currency == "INR", pay.period == "year"

    def one(n: float) -> str:
        if inr and (yearly or n >= LAKH):
            size, unit = LAKH, "" if yearly else "L"
        else:
            size, unit = (1_000_000, "M") if n >= 1_000_000 else (1000, "k") if n >= 1000 else (1, "")
        return f"{floor(n / size * 10 + 0.5) / 10:g}{unit}"  # half up

    amount = one(pay.max) if pay.min is None or pay.min == pay.max else f"{one(pay.min)}–{one(pay.max)}"
    per = " LPA" if inr and yearly else {"year": "/yr", "hour": "/hr"}.get(pay.period, f"/{pay.period}")
    return f"{'up to ' if pay.min is None else ''}{_SIGN.get(pay.currency, pay.currency + ' ')}{amount}{per}"


def whose_estimate(pay: Pay) -> str | None:
    """What stands behind an amount that nobody states: "AI est.". An ad that calls its own figure an estimate states it all the
    same, so nothing does there (is_estimate counts it as one)."""
    return {"ai": "AI est.", "adzuna": "Adzuna est."}.get(pay.source)


def in_short(pay: Pay) -> str:
    """Both, for a notification: "₹18–24 LPA", or "≈ ₹8–12 LPA AI est."."""
    whose = whose_estimate(pay)
    return f"≈ {amount_of(pay)} {whose}" if whose else amount_of(pay)


def rests_on(pay: Pay) -> str:
    """What a job's details say about its pay: what an estimate rests on and how sure it is, or which site states it. Nothing where
    the posting does, or you."""
    if pay.source == "listing":
        return f"Pay is {re.sub('^Stated', 'stated', pay.note)}. The posting itself doesn't say."
    if not whose_estimate(pay):
        return ""
    basis = re.sub(r"^AI estimate:\s*", "", pay.note) if pay.source == "ai" else ""
    return f"Pay is {'the AI' if pay.source == 'ai' else 'Adzuna'}'s estimate, {pay.confidence} confidence{basis and f': {basis}'}"


def period_from(text: str | None) -> str | None:
    """'per-year-salary', '1 YEAR', 'annual', 'monthly', 'hourly'... -> year | month | week | day | hour."""
    t = (text or "").lower()
    for word, period in (("year", "year"), ("annual", "year"), ("month", "month"), ("week", "week"),
                         ("day", "day"), ("daily", "day"), ("hour", "hour")):
        if word in t:
            return period
    return None


# ------------------------------------------------------------------ reading pay out of text
LAKH, CRORE = 100_000, 10_000_000
_NUM = r"\d+(?:\.\d+)?"
# 12,00,000 / 120,000.50; 63.000 (European thousands: a dot and exactly three digits); 12.5
_AMOUNT = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d{1,3}(?:\.\d{3})+(?![\d.,])|\d+(?:\.\d+)?"
_THOUSANDS = r"(?:\d{1,3}(?:,\d{2,3})+|\d{4,8})(?:\.\d+)?"  # 25,000 / 25000 / 10,051.00: pay without a currency is never less
# "up to ₹25 LPA", "a max limit of Rs. 12.5k/month", "up to approximately $1,000,000": a ceiling, not a figure
_UPTO = re.compile(r"(?:up\s*to|upto|max(?:imum)?|till|as\s+high\s+as)(?:\s+(?:limit|of|approximately|approx\.?|about|around))*"
                   r"[\s:]*$", re.I)
_LINE = r"[-\u2010-\u2015]"  # a hyphen, also one that holds its line together, or a dash
_DASH = rf"\s*(?:{_LINE}\s*to\s*{_LINE}|{_LINE}|to)\s*"  # "$8-to-$65 per hour" has one on both sides
_CUR = r"(?:INR|Rs\.?|₹|USD|US\$|\$|EUR|€|GBP|£|SGD|S\$|AED)"
_KEYWORDS = re.compile(r"salar(?:y|ies)|\bctc\b|compensation|stipend|\bpackage\b|\bpay\b|remuneration|\blpa\b|"
                       r"per annum|\bwages?\b|\bearn", re.I)
# Amounts that follow these words are benefits, prizes or company figures, not the pay for the job.
_NOT_PAY_BEFORE = re.compile(r"insurance|cover(?:age)?|medical|bonus|relocation|joining|sign[- ]on|reimburse|"
                             r"allowance|loan|funding|raised|revenue|valuation|turnover|budget|prize|award|grant|"
                             r"\b\dx (?:\w+ ){0,3}(?:pay|salary|ctc)", re.I)  # what a life insurance pays: "2x annual base pay"
# And ones right before these: "a $250,000 equity grant", "$2,000 learning stipend". An intern's "₹15,000 monthly stipend" is pay.
_A_BENEFIT = re.compile(r" ?(?:annual |yearly |one[- ]time )?(?:training budget|(?:joining|sign(?:ing|[- ]?on)|retention|referral|relocation|"
                        r"equity|stock|learning|development|wellness) (?:bonus|grant|award|stipend|budget|allowance|package))", re.I)
# A job board that fills in what the employer left out: "Estimated annual compensation of ₹4–6 LPA based on AmbitionBox".
_ANOTHER_SITES = re.compile(r"\bambition ?box|\bglassdoor|\blevels\.fyi", re.I)
_NOT_PAY = re.compile(r"^\s*(?:crore|cr\b|million|mn\b|billion|bn\b|m\b|b\b|users|customers|employees|"
                      r"funding|raised|valuation|revenue)", re.I)
_PER_MONTH = r"(?:per\s*month|/\s*month|/\s*mo\b|p\.?\s?m\.?(?=\W)|monthly|a\s+month)"
_PER_YEAR = r"(?:per\s*annum|p\.?\s?a\.?(?=\W)|per\s*year|/\s*year|/\s*yr\b|annually|a\s+year|yearly)"
_PER_HOUR = r"(?:per\s*hour|/\s*hr\b|/\s*hour|an\s+hour|hourly)"
_PER = rf"\s*({_PER_MONTH}|{_PER_YEAR}|{_PER_HOUR})"
_MONTHLY = re.compile(r"\bmonthly (?:\w+ )?(?:salary|pay|compensation|remuneration|stipend|package|ctc)\b[^.\n]{0,20}$", re.I)

_LPA_RANGE = re.compile(rf"(?:{_CUR}\s*)?({_NUM})\s*(?:l|lpa|lakhs?|lacs?)?{_DASH}(?:{_CUR}\s*)?({_NUM})\s*"
                        rf"(?:lpa|l\.p\.a\.?|lakhs?|lacs?|l)\b(?P<per>(?!\s*monthly)\s*{_PER_MONTH})?", re.I)
# A single lakh figure. A bare "L" only counts after a currency sign or before a period ("₹6.5L", "6.5 L/yr").
_LPA_ONE = re.compile(rf"(?P<cur>{_CUR}\s*)?(?P<n>{_NUM})\s*(?P<unit>lpa|l\.p\.a\.?|lakhs?|lacs?|l)\b"
                      rf"(?P<per>(?!\s*monthly)\s*(?:{_PER_YEAR}|{_PER_MONTH}))?", re.I)  # "CTC 6 lakhs Monthly incentives"
# "between 8 and 12 LPA" is a range: rewritten as "8 - 12 LPA" before reading.
_BETWEEN = re.compile(rf"\bbetween\s+((?:{_CUR}\s*)?(?:{_AMOUNT})\s*(?:k|l|lpa|lakhs?|lacs?)?)\s+and\s+(?={_CUR}|\d)", re.I)
# Two amounts of one kind with nothing between them are a range whose dash got lost on the way, and get it back: "5L7L a year",
# "4 LPA 6.75 LPA", "20K30K a month", "40,000 60,000 per month".
_LOST_DASH = [re.compile(rf"(?<![\w,])({amount}){unit}\s*(?=(?:{_CUR}\s*)?({amount}){unit}{after})", re.I)
              for amount, unit, after in ((_NUM, r"\s*(?:lpa|lakhs?|lacs?|l)", rf"\b(?:{_PER})?"), (_NUM, r"\s*k", rf"\b(?:{_PER})?"),
                                          (r"\d{1,3}(?:,\d{2,3})*,\d{3}", "", _PER))]
_MONEY = re.compile(rf"({_CUR})\s*({_AMOUNT})\s*(k\b)?(?:{_DASH}(?:{_CUR})?\s*({_AMOUNT})\s*(k\b)?)?"
                    rf"(?:\s*(?:USD|INR|EUR|GBP|SGD|AED)\b)?(?:{_PER})?", re.I)  # "$12,000 - $15,000 USD per month" says it twice
_MONEY_AFTER = re.compile(rf"({_AMOUNT})\s*(k\b)?(?:{_DASH}({_AMOUNT})\s*(k\b)?)?\s*(INR|rupees|rs\b\.?|USD|dollars)\b(?:{_PER})?", re.I)
_BARE = re.compile(rf"(stipend|salary|ctc|compensation|package)\b[\s:\-–]{{0,6}}(?:of\s+|is\s+)?"
                   rf"({_THOUSANDS})(?:{_DASH}({_THOUSANDS}))?(?:{_PER})?", re.I)
_CRORE = re.compile(rf"(?:{_CUR}\s*)?({_NUM})(?:{_DASH}({_NUM}))?\s*(?:cr|crores?)\b", re.I)
_K_RANGE = re.compile(rf"({_NUM})\s*k{_DASH}({_NUM})\s*k\b(?:{_PER})?", re.I)

# What every way of writing pay has: a digit right beside a currency, a unit or a word for pay. Most descriptions have none,
# and looking for that first makes them five times quicker to read.
_ANY_MONEY = re.compile(rf"(?:{_CUR}|\b(?:stipend|salary|ctc|compensation|package)\b[\s:\-–]{{0,6}}(?:of\s+|is\s+)?)\s*\d|"
                        r"\d[\d,.]*\s*(?:k|l|lpa|l\.p\.a|lakhs?|lacs?|cr|crores?|inr|rupees|rs|usd|dollars)\b", re.I)

# Places that ads name beside what they pay there: "US Pay Range", "if located in New York", "(applies to United States candidates
# only)". Nearly all were found in 20,000 ads on 2 Jan 2027. "US Eastern Time" says when, and "US dollars" what in.
_ABROAD = re.compile(
    r"\b(?:U\.S\.A\.|USA|(?:U\.S\.|US)(?! ?\$)|U\.K\.|UK|EMEA|NYC|SF|DC|D\.C\.|(?i:United States|America|Canada|Canadian|Mexico|United Kingdom|London|"
    r"Ireland|Germany|France|Spain|Portugal|Italy|Netherlands|Luxembourg|Greece|Poland|Europe|Singapore|Australia|"
    r"Ontario|British Columbia|Toronto|California|Colorado|Connecticut|Hawaii|Illinois|Maryland|Massachusetts|Minnesota|Nevada|"
    r"New Jersey|New York|Rhode Island|Texas|Vermont|Virginia|Washington|San Francisco|Bay Area|Silicon Valley|San Diego|"
    r"Seattle|Denver|Chicago|Boston|Atlanta|Dallas))(?!\w)(?! (?i:(?:eastern |central |mountain |pacific )?(?:time|hours|shift|dollars?)))")
_HERE = re.compile(r"\bIndian?\b")
_SENTENCES = re.compile(r"(?<!\.[A-Z])[.!?;]\s+|\s[|•]\s")  # where one ends, but not behind "in the U.S."

_CURRENCY = {"inr": "INR", "rs": "INR", "rs.": "INR", "₹": "INR", "usd": "USD", "us$": "USD", "$": "USD",
             "eur": "EUR", "€": "EUR", "gbp": "GBP", "£": "GBP", "sgd": "SGD", "s$": "SGD", "aed": "AED"}


def _num(s: str | None) -> float | None:
    if not s:
        return None
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):  # €63.000
        s = s.replace(".", "")
    return float(s.replace(",", ""))


def _amount(s: str) -> float:
    """A figure a pattern requires (so it's always there)."""
    n = _num(s)
    if n is None:
        raise ValueError(f"no amount in {s!r}")
    return n


def _per(text: str | None) -> str | None:
    if not text:
        return None
    if re.fullmatch(_PER_MONTH, text.strip(), re.I):
        return "month"
    if re.fullmatch(_PER_HOUR, text.strip(), re.I):
        return "hour"
    return "year"


def _benefit(text: str, start: int, end: int) -> bool:
    """True when a benefit's word stands right behind the amount, or the amount follows a benefit/company word ("joining bonus of
    2 lakhs") with no pay word in between ("joining bonus, and CTC 18 LPA" is still pay)."""
    if _A_BENEFIT.match(text, end):
        return True
    window = text[max(0, start - 60): start]
    hits = list(_NOT_PAY_BEFORE.finditer(window))
    if not hits:
        return False
    last = hits[-1]
    after, before = window[last.end():], window[: last.start()]
    if _KEYWORDS.search(after):
        return False
    # an aside about what the pay leaves out: "salary range (excluding equity and bonus): €67.000"
    return not ((re.search(r"\([^()]*$", before) and ")" in after)
                or re.search(r"(?:exclud\w*|not\s+includ\w*)[^.]*$", before, re.I))


class _PayReader:
    """Reads one text. Each pattern has a method that turns a match into a Pay, or into nothing when the words around
    it say it's something else."""

    def __init__(self, text: str, assume_pay: bool, in_india: bool = False):
        self.text = _BETWEEN.sub(r"\1 - ", text.replace("\u00a0", " "))
        self.assume_pay, self.in_india = assume_pay, in_india
        self.found: list[tuple[int, int, Pay]] = []  # where each reading starts and ends

    def read(self) -> Pay | None:
        if not _ANY_MONEY.search(self.text):
            return None
        for gap in _LOST_DASH:
            self.text = gap.sub(self._with_dash, self.text)
        patterns = ((_LPA_RANGE, self._lakh_range), (_LPA_ONE, self._lakhs), (_MONEY, self._money),
                    (_K_RANGE, self._thousands), (_MONEY_AFTER, self._money_after), (_BARE, self._bare),
                    (_CRORE, self._crores))
        for pattern, reading in patterns:
            for m in pattern.finditer(self.text):
                if not _benefit(self.text, *m.span()) and not _ANOTHER_SITES.search(self._line(m)) and (pay := reading(m)):
                    if re.search(r"\bestimat", self._line(m), re.I):
                        pay = replace(pay, confidence="medium")
                    self.found.append((m.start(), m.end(), pay))
        return self._first()

    def _first(self) -> Pay | None:
        """The first figure, and of readings that start together the longest. For a job that can be in India, the first that isn't for a
        place abroad: once the text has named one, another foreign figure only counts if it says that it's for India."""
        abroad = False
        for start, end, pay in sorted(self.found, key=lambda f: (f[0], -f[1])):
            if not self.in_india or pay.currency == "INR":
                return pay
            words = self._whose(start, end)
            abroad = abroad or bool(_ABROAD.search(words))
            if not abroad or _HERE.search(words):
                return pay
        return None

    def _with_dash(self, m: re.Match) -> str:
        low, high, per = m.groups()
        return f"{m[0].rstrip()} - " if (per or self._is_pay(m)) and _amount(low) < _amount(high) else m[0]

    # -------------------------------------------------------------- what the words around an amount say
    def _is_pay(self, m: re.Match) -> bool:
        return self.assume_pay or bool(_KEYWORDS.search(self.text[max(0, m.start() - 90): m.start() + 10]))

    def _line(self, m: re.Match) -> str:
        """The words of its line on both sides of an amount."""
        before, after = self.text[max(0, m.start() - 60): m.start()], self.text[m.end(): m.end() + 60]
        return before.rpartition("\n")[2] + " " + after.partition("\n")[0]

    def _whose(self, start: int, end: int) -> str:
        """The words that can say where a figure is paid: its sentence, as far as the next amount, and the line above when that's its
        heading, because the figure stands alone under it or it ends with a colon."""
        line = self.text.rfind("\n", 0, start) + 1
        before, after = _SENTENCES.split(self.text[line:start])[-1], _SENTENCES.split(self.text[end:].partition("\n")[0])[0]
        if another := re.search(rf"{_CUR}\s*\d", after, re.I):
            after = re.sub(r"[^,(]*:\s*$", "", after[:another.start()])  # "US: $20/hr, India: $8/hr": the second name isn't the first's
        above = self.text[:line].rstrip().rpartition("\n")[2].rstrip()
        return f"{above if above.endswith(':') or not re.search(r'\w', before) else ''}\n{before}{self.text[start:end]}{after}"

    def _of_the_company(self, m: re.Match) -> bool:
        return bool(_NOT_PAY.match(self.text[m.end():]))  # "$5 million in funding", "$2 billion valuation"

    def _period(self, m: re.Match, per: str | None, usual: str) -> str:
        """Over what time a figure is paid: what stands behind it, or before it ("monthly salary of ₹1.7 lakh"), else what's usual."""
        return _per(per) or ("month" if _MONTHLY.search(self.text[max(0, m.start() - 60): m.start()]) else usual)

    def _lakhs_over(self, m: re.Match) -> str:
        """The same for a figure in lakhs. LPA is a year's pay, whatever stands beside it: "Monthly stipend + PPO of 12 LPA"."""
        return "year" if re.search(r"l\.?p\.?a", m[0], re.I) else self._period(m, m["per"], "year")

    def _ceiling(self, m: re.Match) -> bool:
        return bool(_UPTO.search(self.text[max(0, m.start() - 40): m.start()]))

    # -------------------------------------------------------------- one method per pattern
    def _lakh_range(self, m: re.Match) -> Pay | None:
        return make_pay(float(m[1]) * LAKH, float(m[2]) * LAKH, "INR", self._lakhs_over(m), note=m[0])

    def _lakhs(self, m: re.Match) -> Pay | None:
        if any(a <= m.start() < b for a, b, _ in self.found):
            return None  # part of a range already read
        unit = m["unit"].lower()
        if unit == "l" and not (m["cur"] or m["per"]):
            return None  # a bare "12 L" could be anything
        if not (unit.startswith(("lpa", "l.p.a")) or m["per"] or self._is_pay(m)):
            return None  # "5 lakh" on its own is too often an insurance cover or a bonus
        amount = float(m["n"]) * LAKH
        return make_pay(amount, amount, "INR", self._lakhs_over(m), note=m[0], upto=self._ceiling(m))

    def _money(self, m: re.Match) -> Pay | None:
        sign, low, low_k, high, high_k, per = m.groups()
        return self._figures(m, _CURRENCY.get(sign.lower(), "INR"), low, low_k, high, high_k, per)

    def _money_after(self, m: re.Match) -> Pay | None:
        low, low_k, high, high_k, unit, per = m.groups()
        return self._figures(m, "USD" if unit.lower() in ("usd", "dollars") else "INR", low, low_k, high, high_k, per)

    def _figures(self, m: re.Match, currency: str, low: str, low_k: str | None, high: str | None, high_k: str | None,
                 per: str | None) -> Pay | None:
        """An amount or a range with its currency, before or after it."""
        if self._of_the_company(m) or not (per or self._is_pay(m)):
            return None
        lo, hi = _amount(low), _num(high)
        if low_k or (high_k and hi is not None and lo < hi):  # "₹40-50k": the k counts for both
            lo *= 1000
        if hi is not None and (high_k or low_k):
            hi *= 1000
        # no "per month/year": a five-digit rupee figure is a monthly stipend, a bigger one a CTC
        period = self._period(m, per, "month" if (hi or lo) < (200_000 if currency == "INR" else 10_000) else "year")
        return make_pay(lo, hi, currency, period, note=m[0].strip(), upto=hi is None and self._ceiling(m))

    def _thousands(self, m: re.Match) -> Pay | None:
        if not self._is_pay(m):
            return None
        sign = re.search(_CUR, self.text[max(0, m.start() - 6): m.start()], re.I)
        currency = _CURRENCY.get(sign[0].lower(), "INR") if sign else "INR"
        lo, hi = float(m[1]) * 1000, float(m[2]) * 1000
        period = _per(m[3]) or ("month" if currency == "INR" and hi < 200_000 else "year")
        return make_pay(lo, hi, currency, period, note=m[0].strip())

    def _bare(self, m: re.Match) -> Pay | None:
        """"Stipend: 25,000": no currency, but the word says what it is."""
        lo, hi = _num(m[2]), _num(m[3])
        period = _per(m[4]) or ("month" if m[1].lower() == "stipend" or (hi or lo or 0) < 200_000 else "year")
        return make_pay(lo, hi, "INR", period, note=m[0].strip())

    def _crores(self, m: re.Match) -> Pay | None:
        if not self._is_pay(m):
            return None
        return make_pay(float(m[1]) * CRORE, float(m[2]) * CRORE if m[2] else None, "INR", "year", note=m[0].strip())


def parse_pay(text: str | None, assume_pay: bool = False, in_india: bool = False) -> Pay | None:
    """The first pay figure stated in `text`, as a Pay. `assume_pay` is for fields that are known to hold pay
    (a salary field); otherwise amounts only count next to words like salary, CTC or stipend, and lakh figures
    (LPA) always count. `in_india` is for a job that can be done from there: what the text says it pays abroad isn't its
    pay then. Returns None when nothing plausible is stated."""
    pay = _PayReader(text, assume_pay, in_india).read() if text else None
    return pay and replace(pay, note=f"Stated in the posting: “{pay.note[:120]}”")


_BARE_NUMBERS = re.compile(rf"({_NUM})(?:{_DASH}({_NUM}))?")


def typed_pay(text: str) -> Pay | None:
    """Pay as you'd write it for yourself: "18-22 LPA", "40k a month", "6.5L". Numbers alone are lakhs a year ("18-22"),
    and an amount without a currency is in rupees. None when it can't be read."""
    said = text.strip()
    bare = _BARE_NUMBERS.fullmatch(said)
    if bare and float(bare[2] or bare[1]) < 1000:
        pay = make_pay(float(bare[1]) * LAKH, float(bare[2] or bare[1]) * LAKH, "INR", "year")
    else:
        pay = parse_pay(f"₹{said}" if said[:1].isdigit() else said, assume_pay=True)
    return replace(pay, source="you", note=f"You entered “{said[:120]}”") if pay else None
