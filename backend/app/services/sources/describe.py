"""One job's description, from its own site: for a job whose site lists jobs without describing them, when a check hasn't
read it yet (fetching.read_descriptions). Each reader makes the request its site's reader makes for a new job. A careers site
the app has no reader for ("page") is read from its page about the job, if that has the block Google for Jobs reads."""

from collections.abc import Callable

from .base import kind_of
from .eightfold import eightfold_details
from .lookup import eightfold_job, oracle_job, smartrecruiters_posting, workday_path
from .oracle import oracle_details, oracle_site
from .radancy import ld_details, radancy_details
from .rippling import rippling_details
from .safe import safe_get
from .smartrecruiters import smartrecruiters_details
from .workday import workday_details, workday_site

Details = dict  # description, and where the site says them: location, title, posted_at


def _workday(key: str, url: str, _external_id: str | None, what: str) -> Details:
    site = workday_site(key)
    path = workday_path(site, url)
    return workday_details(site, what, path) if path else {}


def _oracle(key: str, url: str, _external_id: str | None, what: str) -> Details:
    job = oracle_job(url)
    return oracle_details(oracle_site(key), what, job) if job else {}


def _eightfold(domain: str, url: str, _external_id: str | None, what: str) -> Details:
    job = eightfold_job(url)
    return eightfold_details(domain, what, job) if job else {}


def _smartrecruiters(company: str, url: str, external_id: str | None, what: str) -> Details:
    posting = smartrecruiters_posting(company, url, external_id)
    return smartrecruiters_details(posting, what) if posting else {}


def _page(_key: str, url: str, _external_id: str | None, _what: str) -> Details:
    _, body, encoding = safe_get(url, ("html",))
    return ld_details(body.decode(encoding or "utf-8", errors="replace"))


READERS: dict[str, Callable[[str, str, str | None, str], Details]] = {
    "workday": _workday,
    "oracle": _oracle,
    "eightfold": _eightfold,
    "smartrecruiters": _smartrecruiters,
    "radancy": lambda _key, url, _external_id, _what: radancy_details(url),
    "rippling": lambda slug, url, _external_id, what: rippling_details(slug, url, what),
    "page": _page,
}


def describable(source: str) -> bool:
    return kind_of(source) in READERS


def describe(source: str, url: str, external_id: str | None, what: str) -> Details:
    """What the job's own site says about it: at least a description, when it has one. Raises DiscoveryError, naming the
    site as `what`, when it refuses."""
    kind, _, key = source.partition(":")
    return READERS[kind](key, url, external_id, what)
