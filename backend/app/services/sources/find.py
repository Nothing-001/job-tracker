"""Find a job on a company's own careers site by its title, with one search request.

A job from an alert email (LinkedIn and the like) can't be checked where it came from, so closing.py follows the same
job on the company's own site. A check's usual listing of a big site is a capped search for your roles and can leave
that job out; this asks the site's own search for the title, the way its careers page does when you type it in.
Full boards (Greenhouse, Lever...) list every job anyway.
"""

from .base import RawPosting
from .eightfold import find_eightfold
from .oracle import find_oracle
from .workday import find_workday

SEARCHABLE = {"workday": find_workday, "eightfold": find_eightfold, "oracle": find_oracle}


def find_by_title(source: str, company: str, title: str) -> list[RawPosting]:
    """Jobs the site's own search returns for this title. Raises DiscoveryError (or an httpx error) when it fails."""
    kind, _, key = source.partition(":")
    if kind not in SEARCHABLE or not key or not title.strip():
        return []
    return SEARCHABLE[kind](key, company, title.strip()[:200])
