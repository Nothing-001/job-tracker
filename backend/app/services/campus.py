"""What companies paid the graduates they hired at your campus, from a list you have: data/users/<you>/campus-pay.csv, a company a line.

    company,also,years,offers,low,middle,high
    Acme,Acme Labs|Acme Semiconductor India,2022-23,44,19,24,31

In lakhs of rupees a year. Low and high hold the middle half of the offers, and "also" has the other names the company's jobs come
under. Hardly a posting for freshers says what it pays, so this is what an estimate can best go by (pay_estimates.py). It says what
a company pays, not whom: leave out one with only an offer or two, which is somebody's own pay.
"""

import csv
import logging
from dataclasses import dataclass

from ..textutil import norm_company
from . import files

log = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class CampusPay:
    company: str
    years: str  # when the offers were made: 2022-23
    offers: int
    low: float  # a quarter of the offers were lower
    middle: float
    high: float  # and a quarter higher

    @property
    def amount(self) -> str:
        return f"{self.low:.3g} LPA" if self.low == self.high else f"{self.low:.3g} to {self.high:.3g} LPA"

    @property
    def said(self) -> str:
        """As an estimate's note names it. By this an estimate is known to have been made next to it."""
        return f"what {self.company[:40]} paid on campus in {self.years} ({self.amount})"

    def __str__(self) -> str:
        return f"{self.amount} for the middle half of {self.offers} offers in {self.years}, {self.middle:.3g} in the middle"


def paid(user_id: int) -> dict[str, CampusPay]:
    """Your list, by each name a company goes by (norm_company). Empty when you have none."""
    path = files.campus_pay(user_id)
    if not path.exists():
        return {}
    found: dict[str, CampusPay] = {}
    with path.open(encoding="utf-8-sig", newline="") as f:  # -sig: what Excel puts at the start of a file
        rows = csv.DictReader(line for line in f if line.strip())
        for row in rows:
            try:
                pay = CampusPay(row["company"].strip(), row["years"].strip(), int(row["offers"]),
                                *(float(row[x]) for x in ("low", "middle", "high")))
            except (KeyError, TypeError, ValueError, AttributeError):
                log.warning("campus-pay.csv: line %d isn't a company with its years, offers and pay", rows.line_num)
                continue
            for name in (pay.company, *(row.get("also") or "").split("|")):
                if key := norm_company(name):
                    found[key] = pay
    return found
