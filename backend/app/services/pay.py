"""Pay ranges for job postings: what the posting states, or a clearly labelled estimate.

Sources, best first:
- "posting": stated by the employer, from the job platform's salary fields or the posting text. High confidence.
- "adzuna": Adzuna's own prediction for an ad that states no salary. Low confidence.
- "ai": the AI's estimate from the company, role, level and city. Never more than medium confidence.

Glassdoor, LinkedIn and similar sites offer no salary data to other apps and forbid scraping, so they aren't used.
"""

import re
from dataclasses import asdict, dataclass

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


@dataclass
class Pay:
    min: float | None
    max: float | None
    currency: str  # ISO 4217, e.g. INR
    period: str  # year | month | week | day | hour
    source: str = "posting"  # posting | adzuna | ai
    confidence: str = "high"  # low | medium | high
    note: str = ""  # where it came from: the stated text, or what an estimate rests on

    def as_dict(self) -> dict:
        return asdict(self)


def make_pay(lo, hi, currency, period, source="posting", confidence="high", note="", upto=False) -> Pay | None:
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
    if lo < floor or hi > ceil or hi > lo * 6:
        return None
    if confidence not in CONFIDENCE:
        confidence = "low"
    return Pay(None if upto else round(lo), round(hi), currency, period, source, confidence, (note or "")[:200])


# Rough figures, only to put pay in different currencies and periods in one order.
_RUPEES = {"INR": 1, "USD": 85, "EUR": 92, "GBP": 108, "SGD": 64, "AED": 23}
_IN_A_YEAR = {"year": 1, "month": 12, "week": 52, "day": 260, "hour": 2080}


def yearly_inr(pay: dict | None) -> float:
    """Stored pay as a yearly amount in rupees, roughly, for sorting: the middle of its range, or its top when that's
    all it states. 0 when there's none, or none in a currency known here."""
    if not pay:
        return 0.0
    lo, hi = pay.get("min"), pay.get("max")
    middle = (hi or 0) if lo is None else (lo + (lo if hi is None else hi)) / 2
    return float(middle) * _IN_A_YEAR.get(pay.get("period") or "", 1) * _RUPEES.get(pay.get("currency") or "", 0)


def period_from(text: str | None) -> str | None:
    """'per-year-salary', '1 YEAR', 'annual', 'monthly', 'hourly'... -> year | month | week | day | hour."""
    t = (text or "").lower()
    for word, period in (("year", "year"), ("annual", "year"), ("month", "month"), ("week", "week"),
                         ("day", "day"), ("daily", "day"), ("hour", "hour")):
        if word in t:
            return period
    return None


# ------------------------------------------------------------------ reading pay out of text
_NUM = r"\d+(?:\.\d+)?"
# 12,00,000 / 120,000.50; 63.000 (European thousands: a dot and exactly three digits); 12.5
_AMOUNT = r"\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d{1,3}(?:\.\d{3})+(?![\d.,])|\d+(?:\.\d+)?"
# "up to ₹25 LPA", "a max limit of Rs. 12.5k/month", "up to approximately $1,000,000": a ceiling, not a figure
_UPTO = re.compile(r"(?:up\s*to|upto|max(?:imum)?|till|as\s+high\s+as)(?:\s+(?:limit|of|approximately|approx\.?|about|around))*"
                   r"[\s:]*$", re.I)
_DASH = r"\s*(?:-|–|—|to)\s*"
_CUR = r"(?:INR|Rs\.?|₹|USD|US\$|\$|EUR|€|GBP|£|SGD|S\$|AED)"
_KEYWORDS = re.compile(r"salar(?:y|ies)|\bctc\b|compensation|stipend|\bpackage\b|\bpay\b|remuneration|\blpa\b|"
                       r"per annum|\bwages?\b|\bearn", re.I)
# Amounts that follow these words are benefits, prizes or company figures, not the pay for the job.
_NOT_PAY_BEFORE = re.compile(r"insurance|cover(?:age)?|medical|bonus|relocation|joining|sign[- ]on|reimburse|"
                             r"allowance|loan|funding|raised|revenue|valuation|turnover|budget|prize|award|grant", re.I)
_NOT_PAY = re.compile(r"^\s*(?:crore|cr\b|million|mn\b|billion|bn\b|m\b|b\b|users|customers|employees|"
                      r"funding|raised|valuation|revenue)", re.I)
_PER_MONTH = r"(?:per\s*month|/\s*month|/\s*mo\b|p\.?\s?m\.?(?=\W)|monthly|a\s+month)"
_PER_YEAR = r"(?:per\s*annum|p\.?\s?a\.?(?=\W)|per\s*year|/\s*year|/\s*yr\b|annually|a\s+year|yearly)"
_PER_HOUR = r"(?:per\s*hour|/\s*hr\b|/\s*hour|an\s+hour|hourly)"

_LPA_RANGE = re.compile(rf"(?:{_CUR}\s*)?({_NUM})\s*(?:l|lpa|lakhs?|lacs?)?{_DASH}(?:{_CUR}\s*)?({_NUM})\s*"
                        r"(?:lpa|l\.p\.a\.?|lakhs?|lacs?|l)\b", re.I)
# A single lakh figure. A bare "L" only counts after a currency sign or before a period ("₹6.5L", "6.5 L/yr").
_LPA_ONE = re.compile(rf"(?P<cur>{_CUR}\s*)?(?P<n>{_NUM})\s*(?P<unit>lpa|l\.p\.a\.?|lakhs?|lacs?|l)\b"
                      rf"(?P<per>\s*{_PER_YEAR})?", re.I)
# "between 8 and 12 LPA" is a range: rewritten as "8 - 12 LPA" before reading.
_BETWEEN = re.compile(rf"\bbetween\s+((?:{_CUR}\s*)?(?:{_AMOUNT})\s*(?:k|l|lpa|lakhs?|lacs?)?)\s+and\s+(?={_CUR}|\d)", re.I)
_MONEY = re.compile(rf"({_CUR})\s*({_AMOUNT})\s*(k\b)?(?:{_DASH}(?:{_CUR})?\s*({_AMOUNT})\s*(k\b)?)?"
                    rf"(?:\s*({_PER_MONTH}|{_PER_YEAR}|{_PER_HOUR}))?", re.I)
_MONEY_AFTER = re.compile(rf"({_AMOUNT})\s*(k\b)?(?:{_DASH}({_AMOUNT})\s*(k\b)?)?\s*(INR|rupees|rs\b\.?|USD|dollars)\b"
                          rf"(?:\s*({_PER_MONTH}|{_PER_YEAR}|{_PER_HOUR}))?", re.I)
_BARE = re.compile(rf"(stipend|salary|ctc|compensation|package)\b[\s:\-–]{{0,6}}(?:of\s+|is\s+)?"
                   rf"(\d{{1,3}}(?:,\d{{2,3}})+|\d{{4,8}})(?:{_DASH}(\d{{1,3}}(?:,\d{{2,3}})+|\d{{4,8}}))?"
                   rf"(?:\s*({_PER_MONTH}|{_PER_YEAR}|{_PER_HOUR}))?", re.I)
_CRORE = re.compile(rf"(?:{_CUR}\s*)?({_NUM})(?:{_DASH}({_NUM}))?\s*(?:cr|crores?)\b", re.I)
_K_RANGE = re.compile(rf"({_NUM})\s*k{_DASH}({_NUM})\s*k\b(?:\s*({_PER_MONTH}|{_PER_YEAR}|{_PER_HOUR}))?", re.I)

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


def _upto(text: str, start: int) -> bool:
    return bool(_UPTO.search(text[max(0, start - 40): start]))


def _per(text: str | None) -> str | None:
    if not text:
        return None
    if re.fullmatch(_PER_MONTH, text.strip(), re.I):
        return "month"
    if re.fullmatch(_PER_HOUR, text.strip(), re.I):
        return "hour"
    return "year"


def _near_keyword(text: str, start: int) -> bool:
    return bool(_KEYWORDS.search(text[max(0, start - 90): start + 10]))


def _benefit(text: str, start: int) -> bool:
    """True when the amount follows a benefit/company word ("joining bonus of 2 lakhs") with no pay word in
    between ("joining bonus, and CTC 18 LPA" is still pay)."""
    window = text[max(0, start - 50): start]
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


def parse_pay(text: str | None, assume_pay: bool = False) -> Pay | None:
    """The first pay figure stated in `text`, as a Pay. `assume_pay` is for fields that are known to hold pay
    (a salary field); otherwise amounts only count next to words like salary, CTC or stipend, and lakh figures
    (LPA) always count. Returns None when nothing plausible is stated."""
    if not text:
        return None
    text = _BETWEEN.sub(r"\1 - ", text.replace(" ", " "))
    found: list[tuple[int, int, Pay]] = []

    for m in _LPA_RANGE.finditer(text):
        if _benefit(text, m.start()):
            continue
        pay = make_pay(float(m.group(1)) * 100_000, float(m.group(2)) * 100_000, "INR", "year", note=m.group(0))
        if pay:
            found.append((m.start(), m.end(), pay))
    for m in _LPA_ONE.finditer(text):
        if any(a <= m.start() < b for a, b, _ in found):
            continue  # part of a range already read
        unit = m.group("unit").lower()
        if unit == "l" and not (m.group("cur") or m.group("per")):
            continue  # a bare "12 L" could be anything
        per_annum = unit.startswith(("lpa", "l.p.a")) or m.group("per")
        if _benefit(text, m.start()) or not (per_annum or assume_pay or _near_keyword(text, m.start())):
            continue  # "5 lakh" on its own is too often an insurance cover or a bonus
        lo = float(m.group("n")) * 100_000
        pay = make_pay(lo, lo, "INR", "year", note=m.group(0), upto=_upto(text, m.start()))
        if pay:
            found.append((m.start(), m.end(), pay))
    for m in _MONEY.finditer(text):
        if _NOT_PAY.match(text[m.end():]) or _benefit(text, m.start()):
            continue
        if not (assume_pay or _near_keyword(text, m.start()) or m.group(6)):
            continue
        currency = _CURRENCY.get(m.group(1).lower(), "INR")
        lo = _amount(m.group(2)) * (1000 if m.group(3) else 1)
        hi = _num(m.group(4))
        if hi is not None:
            hi *= 1000 if (m.group(5) or m.group(3)) else 1
        period = _per(m.group(6))
        if period is None:  # no "per month/year": a five-digit rupee figure is a monthly stipend, a bigger one a CTC
            top = hi or lo
            period = "month" if (currency == "INR" and top < 200_000) or (currency != "INR" and top < 10_000) else "year"
        pay = make_pay(lo, hi, currency, period, note=m.group(0).strip(), upto=hi is None and _upto(text, m.start()))
        if pay:
            found.append((m.start(), m.end(), pay))
    for m in _K_RANGE.finditer(text):
        if _benefit(text, m.start()) or not (assume_pay or _near_keyword(text, m.start())):
            continue
        cur = re.search(_CUR, text[max(0, m.start() - 6): m.start()], re.I)
        currency = _CURRENCY.get(cur.group(0).lower(), "INR") if cur else "INR"
        lo, hi = float(m.group(1)) * 1000, float(m.group(2)) * 1000
        period = _per(m.group(3)) or ("month" if currency == "INR" and hi < 200_000 else "year")
        pay = make_pay(lo, hi, currency, period, note=m.group(0).strip())
        if pay:
            found.append((m.start(), m.end(), pay))
    for m in _MONEY_AFTER.finditer(text):
        if _NOT_PAY.match(text[m.end():]) or _benefit(text, m.start()):
            continue
        if not (assume_pay or _near_keyword(text, m.start()) or m.group(6)):
            continue
        unit = m.group(5).lower()
        currency = "USD" if unit in ("usd", "dollars") else "INR"
        lo = _amount(m.group(1)) * (1000 if m.group(2) else 1)
        hi = _num(m.group(3))
        if hi is not None:
            hi *= 1000 if (m.group(4) or m.group(2)) else 1
        period = _per(m.group(6)) or ("month" if (hi or lo) < (200_000 if currency == "INR" else 10_000) else "year")
        pay = make_pay(lo, hi, currency, period, note=m.group(0).strip(), upto=hi is None and _upto(text, m.start()))
        if pay:
            found.append((m.start(), m.end(), pay))
    for m in _BARE.finditer(text):
        if _benefit(text, m.start()):
            continue
        low, high = _num(m.group(2)), _num(m.group(3))
        period = _per(m.group(4))
        if period is None:
            period = "month" if m.group(1).lower() == "stipend" or (high or low or 0) < 200_000 else "year"
        pay = make_pay(low, high, "INR", period, note=m.group(0).strip())
        if pay:
            found.append((m.start(), m.end(), pay))
    for m in _CRORE.finditer(text):
        if _benefit(text, m.start()) or not (assume_pay or _near_keyword(text, m.start())):
            continue
        lo = float(m.group(1)) * 10_000_000
        hi = float(m.group(2)) * 10_000_000 if m.group(2) else None
        pay = make_pay(lo, hi, "INR", "year", note=m.group(0).strip())
        if pay:
            found.append((m.start(), m.end(), pay))
    if not found:
        return None
    # Readings that overlap describe the same text: keep the most complete (longest). Then the first one wins.
    found.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    best, end = found[0], found[0][1]
    for f in found[1:]:
        if f[0] >= end:
            break
        end = max(end, f[1])
        if f[1] - f[0] > best[1] - best[0]:
            best = f
    pay = best[2]
    pay.note = f"Stated in the posting: “{pay.note[:120]}”"
    return pay


# ------------------------------------------------------------------ the AI's estimate
AI_RULES = (
    "pay: estimate the likely pay for this job (a labelled estimate about the job, not a claim about the "
    "candidate, so the resume rules don't apply to it). Price the experience the posting asks for: its stated "
    "years, else the candidate's level. Full-time roles: annual "
    "CTC as usually quoted in that country (pay_period 'year'). Internships: the monthly stipend (pay_period "
    "'month'). pay_min and pay_max are full amounts in pay_currency (an ISO code, INR for India): 1800000 for "
    "18 LPA, 60000 for 60k a month. Base it on what's widely reported for this company and level (new-grad and "
    "campus packages, intern stipends), the role and the city; prefer a wider range to false precision. Where "
    "the job lists pay stated in other postings, treat those figures as real evidence: stay close to the same "
    "company's pay for a similar level and say so in pay_basis, but don't copy a figure across different "
    "seniority. pay_confidence: 'medium' only when this company's pay at this level is widely reported or a "
    "stated figure from the same company at a similar level supports the range, otherwise 'low'. "
    "pay_basis: one short phrase on what the estimate rests on. If the posting states pay, copy it. If you "
    "can't make a reasonable estimate, set pay_period to 'none' and the amounts to null."
)
AI_FIELDS = {
    "pay_min": {"type": ["number", "null"]},
    "pay_max": {"type": ["number", "null"]},
    "pay_currency": {"type": "string"},
    "pay_period": {"type": "string", "enum": ["year", "month", "none"]},
    "pay_confidence": {"type": "string", "enum": ["low", "medium"]},
    "pay_basis": {"type": "string"},
}


def from_ai(item) -> Pay | None:
    """An AI estimate from an output item with the AI_FIELDS; confidence is capped at medium."""
    period = getattr(item, "pay_period", None)
    if period not in ("year", "month"):
        return None
    confidence = "medium" if getattr(item, "pay_confidence", "") == "medium" else "low"
    basis = (getattr(item, "pay_basis", "") or "").strip()
    return make_pay(getattr(item, "pay_min", None), getattr(item, "pay_max", None),
                    getattr(item, "pay_currency", "") or "INR", period, "ai", confidence,
                    f"AI estimate: {basis}" if basis else "AI estimate")
