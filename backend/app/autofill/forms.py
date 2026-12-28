"""Which of a page's fields are the job's application, and what a page wants from you first. Pure functions: no browser needed.

Pages about jobs are full of other boxes: a newsletter, a search, a comment, a chat, a sign-in, a "check my resume". Your
details go into the application, and into the form that makes you an account for it. On 28 Dec 2026 the helper typed Kush's email
address into a job blog's newsletter box, because it filled any box it knew something for.

A password on a page doesn't make it a sign-in: Siemens asks for a new one in the first step of its application, between your
phone number and your resume. So each form is judged by itself."""

import re
from urllib.parse import urlsplit

from ..job_pages import host_of, without_tracking
from .page import Gist
from .planner import FieldInfo
from .questions import classify

_NAME, _CONTACT = {"first_name", "last_name", "full_name"}, {"email", "phone"}
# What the other boxes call themselves. The second list's words can also stand on a part of an application ("Already have an
# account? Sign in"), so they count for a small box only.
_OTHER = re.compile(
    r"newsletter|subscri|job ?alerts?|talent (?:community|network|pool)|introduce yourself|\bcomment|leave a reply|contact us|enquir|inquir"
    r"|feedback|call ?back|request a demo|send (?:us )?(?:a )?message|\bchat|cookie|\bats\b"
    r"|(?:check|analy[sz]e|score|review|build) (?:my|your) (?:resume|cv|eligib)|resume (?:score|check|build)", re.I)
_SMALL_OTHER = re.compile(
    r"\balerts?\b|notif(?:y|ied)|similar jobs|(?:stay|keep|get) (?:in touch|connected|updated|informed|updates|matched)|search|filter|keyword"
    r"|\b(?:log|sign) ?(?:in|up)\b|consent|eligib", re.I)
_NO_JOB = re.compile(r"talent (?:community|network|pool)|introduce yourself|refer (?:a|your) friend", re.I)  # an application, for nothing
_NOT_ASKED = re.compile(r"^\W*(?:search|keywords?|find (?:a )?jobs?|job title or)\b|^\W*(?:what|where)\W*$|newsletter|subscribe", re.I)


def _is_other(fields: list[FieldInfo]) -> bool:
    words = fields[0].place
    small = sum(f.type not in ("checkbox", "radio") for f in fields) <= 2
    return bool(_OTHER.search(words) or (small and _SMALL_OTHER.search(words)))


def _is_for_no_job(fields: list[FieldInfo]) -> bool:
    return bool(fields[0].box) and bool(_NO_JOB.search(fields[0].place))


def _keys(fields: list[FieldInfo]) -> set[str]:
    return {k for f in fields if f.type != "password" and (k := classify(f.label, f.name, f.id)) and k != "sensitive"}


def _passwords(fields: list[FieldInfo]) -> int:
    return sum(f.type == "password" for f in fields)


def _boxes(fields: list[FieldInfo]) -> dict[tuple[int, int], list[FieldInfo]]:
    """The fields of each form or dialog, without searches and the like."""
    boxes: dict[tuple[int, int], list[FieldInfo]] = {}
    for f in fields:
        if not _NOT_ASKED.search(f.label or f.name):
            boxes.setdefault((f.frame, f.box), []).append(f)
    return boxes


def _is_whole(fields: list[FieldInfo], strict: bool) -> bool:
    """A form that can only be an application: it asks who you are and how to reach you, and for more, mostly your resume.
    On a page that's neither the company's nor its platform's (`strict`) it must ask for all three. One that wants a password and
    no resume makes you an account (sign_up)."""
    keys = _keys(fields)
    resume = any(f.type == "file" and classify(f.label, f.name, f.id) == "resume" for f in fields)
    other = bool(fields[0].box) and _is_other(fields)
    if strict:
        return resume and bool(keys & _NAME) and bool(keys & _CONTACT) and not other
    if resume and keys & (_NAME | _CONTACT):
        return not _is_for_no_job(fields)
    return bool(keys & _NAME) and bool(keys & _CONTACT) and len(keys) >= 3 and not other and not _passwords(fields)


def _is_step(fields: list[FieldInfo]) -> bool:
    """Part of an application, on a page where you're applying: "What's your email?", or five questions. A small box that calls
    itself something else isn't, and neither is one with a password."""
    return not _passwords(fields) and not _is_other(fields) and (bool(_keys(fields)) or any(f.required for f in fields))


def application(fields: list[FieldInfo], url: str, trusted: bool, applied: bool) -> list[FieldInfo]:
    """The fields of the application form, or none when the page hasn't one. `trusted`: it's the company's own page, or its
    hiring platform's. `applied`: Apply was pressed on the way here, or a part of the form was filled in: it can come in steps."""
    boxes = _boxes(fields)
    whole = {at for at, inside in boxes.items() if _is_whole(inside, strict=not trusted)}
    if trusted and (applied or says_applying(url)):
        # A box for nothing but an email address can be the first step, or somebody's mailing list: the address tells.
        email = says_applying(url) and not whole
        whole |= {at for at, inside in boxes.items() if _is_step(inside) and (email or _keys(inside) != {"email"})}
    return [f for at, inside in boxes.items() if at in whole for f in inside]


def sign_up(fields: list[FieldInfo]) -> list[FieldInfo]:
    """The form that makes you an account, if there is one. It asks for your name beside the password, or for the password twice; a
    form that signs you in does neither."""
    return [f for inside in _boxes(fields).values() if not _is_for_no_job(inside)
            and (keys := _keys(inside)) and (_passwords(inside) > 1 or (_passwords(inside) and keys & _NAME)) for f in inside]


_APPLYING = re.compile(
    r"(?:^|[/?&#=_-])(?:apply|easy-apply|applymanually|application|applicant|jobapply|candidate|oneclick-ui|viewform)(?:$|[/?&#=_-])", re.I)


def says_applying(url: str) -> bool:
    """An address past the Apply button: /careers/apply?pid=12, /job/12/apply/email, /oneclick-ui/…"""
    return bool(_APPLYING.search(without_tracking(url)))


# ------------------------------------------------------------------ what a page wants first
_SIGN_IN_SITES = ("accounts.google.com", "login.microsoftonline.com", "login.microsoft.com", "login.live.com", "appleid.apple.com",
                  "auth0.com", "okta.com", "onelogin.com")
_SIGN_IN = re.compile(r"/(?:[\w-]*(?:log-?in|sign-?in)|sign_in|sso|saml2?|oauth2?|authorize|authenticate)(?:[/.;]|$)", re.I)
_SIGN_IN_WORDS = re.compile(r"^\W*(?:sign|log) ?(?:in|on)\b", re.I)


def signs_you_in(url: str) -> bool:
    """A site that does nothing but sign you in to another."""
    host = host_of(url)
    return any(host == s or host.endswith("." + s) for s in _SIGN_IN_SITES)


def is_sign_in(url: str, gist: Gist, fields: list[FieldInfo], found: list[FieldInfo] | None = None) -> bool:
    """A sign-in, which is yours alone. A page that wants a password is one, unless the form that was `found` on it is the one that
    wants it, or asks for your resume. Some ask for your email address first, and for the password on the next page: those are told by
    their address or their title."""
    if signs_you_in(url):
        return True
    if _passwords(fields):
        return not any(f.type in ("password", "file") for f in found or [])
    says = _SIGN_IN.search(urlsplit(url).path) or any(_SIGN_IN_WORDS.search(t) for t in (gist.title, *gist.headings[:1]))
    return bool(says) and 0 < sum(f.type not in ("checkbox", "radio", "file") for f in fields) <= 2


_CHECK = re.compile(
    r"verify(?:ing)? (?:that )?you(?:(?:'|’)re| are) (?:a |not a )?(?:human|person|robot|bot)|confirm (?:that )?you are (?:a )?human"
    r"|performing security verification|just a moment|checking (?:your browser|if the site connection)|security check|human verification"
    r"|access (?:is|has been) temporarily (?:restricted|blocked)|unusual (?:activity|traffic)|press (?:and|&) hold|are you a (?:robot|human)", re.I)
_REFUSES = re.compile(r"^\W*(?:access denied|403\b|request blocked|sorry, you have been blocked|you have been blocked)", re.I)
_CHECK_FRAME = re.compile(r"//(?:[\w-]+\.)*(?:captcha-delivery|challenges\.cloudflare|hcaptcha|arkoselabs|perimeterx|px-cloud)\.", re.I)
SHORT = 1500  # such pages say little else, while a job's page or a form can have the same words somewhere in it


def is_bot_check(gist: Gist) -> bool:
    """A page that wants to know whether you're a person. Answering is yours: the helper waits, and never tries to get past. The
    question itself can be in a frame, on a page that's empty otherwise."""
    return (gist.length < SHORT and bool(_CHECK.search(f"{gist.top} {gist.text}"))) or (
        gist.length < 200 and any(_CHECK_FRAME.search(f) for f in gist.frames))


def refuses(gist: Gist) -> bool:
    return gist.length < SHORT and any(_REFUSES.search(t) for t in (gist.title, gist.text))
