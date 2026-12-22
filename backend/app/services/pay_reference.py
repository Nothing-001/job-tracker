"""Pay that other postings really state, shown to the AI so its estimate rests on data and not on memory alone.

An AI estimate of "what this company pays a fresher" comes from what the model remembers. When one of your own
stored postings states pay (a platform's salary field, or "CTC 18-24 LPA" in the text), that is better evidence:
the same company's other stated figures first, then similar titles in the same country. Only pay a posting
states counts: other AI estimates and Adzuna's guesses would just feed the estimate back to itself.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import JobPosting
from ..textutil import norm_company, tokens
from .sources.base import is_indian

MAX_LINES = 3
_SAME_TITLE = 0.5  # how alike two titles must be (shared words / all words) for a different company's pay to count


def _title_words(title: str | None) -> set[str]:
    return {w for w in tokens(title or "") if len(w) > 1 and not w.isdigit()}


def _alike(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _money(n: float | None, currency: str) -> str:
    if n is None:
        return "?"
    return f"{currency} {n:,.0f}"


class PayReference:
    """The stated pay in one user's postings, read once, then looked up for any number of jobs."""

    def __init__(self, db: Session, user_id: int):
        self._rows: list[tuple[int, str, str, str | None, dict]] = []
        rows = db.execute(
            select(JobPosting.id, JobPosting.company, JobPosting.title, JobPosting.location, JobPosting.pay)
            .where(JobPosting.user_id == user_id, JobPosting.pay.is_not(None))
        ).all()
        for jid, company, title, location, pay in rows:
            if isinstance(pay, dict) and pay.get("source") == "posting" and (pay.get("min") or pay.get("max")):
                self._rows.append((jid, norm_company(company), title or "", location, pay))

    def lines(self, jp: JobPosting, limit: int = MAX_LINES) -> list[str]:
        """Up to `limit` short lines about stated pay for `jp`'s company or for similar jobs, most useful first."""
        company, words = norm_company(jp.company), _title_words(jp.title)
        place = bool(jp.location)
        indian = is_indian(jp.location)
        scored: list[tuple[int, float, tuple[int, str, str, str | None, dict]]] = []
        for row in self._rows:
            jid, row_company, title, _, pay = row
            if jid == jp.id:
                continue
            same_country = (pay.get("currency") == "INR") == indian  # pay in two countries isn't comparable
            similar = _alike(words, _title_words(title))
            if company and row_company == company and (same_country or not place):
                scored.append((0, similar, row))  # the same employer: always relevant
            elif place and same_country and similar >= _SAME_TITLE:
                scored.append((1, similar, row))
        scored.sort(key=lambda t: (t[0], -t[1]))
        out = []
        for _, _, (_, _, title, location, pay) in scored[:limit]:
            cur = pay.get("currency") or "INR"
            lo, hi = pay.get("min"), pay.get("max")
            amount = _money(hi, cur) if lo is None else f"{_money(lo, cur)} to {_money(hi, cur)}"
            where = f" ({location})" if location else ""
            out.append(f"{title}{where}: {amount} per {pay.get('period') or 'year'}")
        return out
