"""The way from a job's page to its application form: which link or button is next. Pure functions over what page.py read.

On the company's own page, or its hiring platform's, that's an Apply button, pressed as you would press it: many sites get ready
for you on that press, and answer "session timed out" when only the address behind it is opened (D. E. Shaw, HCLTech). On a page
that only lists the job it's the link to the company's posting; there the helper opens links and leaves buttons to you, because
on a job board where you're signed in, pressing Apply can be the application itself."""

import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from ..blocked_sites import blocked_host
from ..job_pages import (
    Link,
    elsewhere,
    host_of,
    is_a_posting,
    is_companys,
    is_titled,
    same_link,
    takes_applications,
    way_to_posting,
)
from .page import Click

_APPLY = re.compile(
    r"^\W*(?:easy |quick )?apply\b(?:\W+[\w.&'’]+){0,8}\W*$"
    r"|^\W*(?:click(?: here)?|proceed|continue|log ?in|sign in|register|go) (?:to|and|&) apply\b"
    r"|^\W*(?:start|begin|continue(?: to| with)?|go to|open)(?: your| my| an?| the)? (?:job )?application\b"
    r"|^\W*(?:jetzt |hier |online )?bewerben\b|^\W*(?:je )?postule[rz]?\b|^\W*candidat(?:er|i|ar-se)\b|^\W*(?:aplicar|solicitar|inscribirse)\b"
    r"|^\W*solliciteer\b", re.I)
_NOT_APPLY = re.compile(
    r"with (?:linked ?in|indeed|seek|xing|google|facebook|whatsapp|github|resume|cv|ai\b)|autofill|last application|filter|later|coupon"
    r"|changes|(?:1|one)[- ]click|status|withdraw|internal|employee|refer|similar|other|multiple|all jobs|notify|before you|tips", re.I)
_CLEARLY = re.compile(r"\b(?:now|here|online|manually|for (?:this|the)|to this|on|via|at|application|jetzt)\b", re.I)
_INTERESTED = re.compile(r"^\W*i(?:'|’)?m interested\W*$", re.I)  # SmartRecruiters' Apply. Elsewhere it can be a chat, or an answer.
_AT_ONCE = re.compile(r"^\W*(?:easy|quick|express) apply\b", re.I)  # when you're signed in, one press can be the whole application
_CAMPUS = ("joinsuperset.com",)  # Kush's placement cell: signed in, and not known what its Apply does on the press
_MANUALLY = re.compile(r"^\W*apply manually\W*$", re.I)  # Workday's: not "Autofill with Resume", which takes its own reading of it
_CAREERS = re.compile(r"career|jobs?\b|join[-_ ]us|work[-_ ]with[-_ ]us|hiring|portal", re.I)


@dataclass(frozen=True)
class Step:
    do: Literal["go", "press", "yours"]  # open an address, press a button, or leave it to you
    click: Click | None = None
    url: str = ""

    @property
    def key(self) -> str:
        """What makes it the same step again, so none is taken twice."""
        return self.url or (pressed(self.click) if self.click else "")


def pressed(c: Click) -> str:
    return f"{c.frame} {c.text} {c.heading} {c.look} {c.url}"


def is_apply(c: Click, url: str) -> bool:
    if c.menu or not (c.visible or c.link):
        return False
    if _INTERESTED.search(c.text):
        return host_of(url).endswith("smartrecruiters.com")
    return any(_APPLY.search(t) and not _NOT_APPLY.search(t) for t in (c.text, c.hint) if t)


def _names_it(c: Click, company: str | None, role: str | None) -> bool:
    """It says which job it's for, and it's this one."""
    slug = re.sub(r"\d{3,}", " ", urlsplit(c.url).path.rstrip("/").rsplit("/", 1)[-1])
    return any(is_titled(t, role, company) for t in (c.hint, c.heading, slug))


def _one_of_many(c: Click, all_of_them: list[Click]) -> bool:
    """One of several alike that lead to different places: the Apply buttons in a list of other jobs."""
    alike = [o for o in all_of_them if (o.text.lower(), o.look, o.link) == (c.text.lower(), c.look, c.link)]
    return len({o.url or o.heading for o in alike}) > 1


def _best(options: list[Click], company: str | None, role: str | None) -> Click | None:
    """The Apply button of this job. None when all there are belong to a list and none of them names it."""
    def rank(c: Click) -> tuple:
        return (bool(_MANUALLY.search(c.text)), _names_it(c, company, role), not _one_of_many(c, options), bool(_CLEARLY.search(c.text)),
                not c.frame_part, -c.frame, -c.idx)

    return max((c for c in options if not _one_of_many(c, options) or _names_it(c, company, role)), key=rank, default=None)


def _on_their_page(options: list[Click], links: list[Link], here: str, company: str | None, role: str | None) -> Step | None:
    best = _best([c for c in options if c.visible], company, role)
    if best is not None:
        campus = any(host_of(here).endswith(site) for site in _CAMPUS)
        return Step("yours" if campus or _AT_ONCE.search(best.text) else "press", best)
    onward = way_to_posting(links, here, company, role) or _in_its_list(links, here, company, role)
    return Step("go", url=onward) if onward else None


def _in_its_list(links: list[Link], here: str, company: str | None, role: str | None) -> str | None:
    """This job in the company's list of openings, when a listing led no further than that: the one entry with its title."""
    if is_a_posting(here, role, company):
        return None  # a job's own page lists others like it
    named = [link.url for link in links if is_titled(link.text, role, company) and takes_applications(link.url, company)]
    return named[0] if named and all(same_link(url, named[0]) for url in named) else None


def _on_a_listing(options: list[Click], links: list[Link], here: str, company: str | None, role: str | None) -> Step | None:
    if onward := way_to_posting(links, here, company, role):
        return Step("go", url=onward)
    best = _best([c for c in options if c.link], company, role)
    if best is not None:
        return Step("yours" if blocked_host(host_of(best.url)) else "go", best, best.url)
    home = next((link.url for link in elsewhere(links, here) if is_companys(host_of(link.url), company)
                 and _CAREERS.search(link.url)), None)
    if home:
        return Step("go", url=home)
    button = _best([c for c in options if c.visible], company, role)
    return Step("yours", button) if button else None


def next_step(clicks: list[Click], here: str, company: str | None, role: str | None, tried: Collection[str] = ()) -> Step | None:
    """What to do on this page to get closer to the form; None when nothing on it clearly leads there."""
    links = [Link(c.url, f"{c.text} {c.hint}".strip(), c.near) for c in clicks if c.link and c.url not in tried]
    options = [c for c in clicks if is_apply(c, here) and pressed(c) not in tried and c.url not in tried]
    way = _on_their_page if takes_applications(here, company) else _on_a_listing
    return way(options, links, here, company, role)
