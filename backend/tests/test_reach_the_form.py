"""Form filling finds its way from a job's link to the form, fills the application and nothing else, and leaves to you what's
yours. The pages are made up, with the traps of real ones: of 54 job pages tried on 28 Dec 2026, the helper reached the form
on 11, and on one job blog it had typed Kush's email address into the newsletter box."""

import json
import os

import pytest

from app import blocked_sites, job_pages
from app.autofill import forms, runner
from app.autofill.forms import application, is_bot_check, is_sign_in, says_applying, sign_up
from app.autofill.page import Click, Gist, fields
from app.autofill.planner import FieldInfo as F
from app.autofill.way import Step, is_apply, next_step

from .made_up_web import Web, window

ROLE, COMPANY = "Software Engineer (Freshers)", "Acme"
BLOG, ACME = "http://jobsforfreshers.test/acme-2027/", "http://careers.acme.test/job/ACME2016168/Software-Engineer"


# ------------------------------------------------------------------ which boxes are the application (no browser)
def box(n, place, *labels, kind="text"):
    kinds = {"resume": "file", "password": "password"}
    return [F(0, n * 10 + i, "input", next((k for word, k in kinds.items() if word in label.lower()), kind), label=label, box=n, place=place)
            for i, label in enumerate(labels)]


NEWSLETTER = box(1, "newsletter-form Get new jobs by email Subscribe", "your@email.com")
COMMENT = box(2, "commentform Leave a Reply Post Comment", "Name *", "Email *", "Website", "Comment *")
CHECKER = box(3, "dialog Check Your Eligibility Analyse My Resume", "Click to upload your resume")
APPLICATION = box(4, "application Submit application", "First name", "Last name", "Email", "Phone", "Resume/CV")
CONTACT = box(5, "Contact us Send message", "Full name", "Email", "Phone", "Message")
COMMUNITY = box(6, "Join our Talent Community Submit", "Full name", "Email", "Resume")
SIGN_IN = box(7, "login Continue", "Email", "Password")
SIGN_UP = box(8, "register Create account", "Email Address *", "Password *", "Verify New Password *")
IN_ONE = box(9, "step 1 Next", "First name", "Email", "Password", "Password confirmation", "Resume")  # Siemens' application


def names(fields):
    return [f.label for f in fields]


def test_other_peoples_boxes_are_never_the_application():
    for trusted in (False, True):
        assert application(NEWSLETTER + COMMENT + CHECKER + CONTACT + COMMUNITY, BLOG, trusted, applied=False) == []
    assert application(NEWSLETTER + COMMENT, ACME, trusted=True, applied=True) == []


def test_the_application_is_found_among_them():
    everything = NEWSLETTER + COMMENT + APPLICATION + CHECKER
    for trusted in (False, True):
        assert names(application(everything, ACME, trusted, applied=False)) == names(APPLICATION)
    # On a page that isn't the company's, a form without a resume could be anybody's.
    assert application(APPLICATION[:4], BLOG, trusted=False, applied=False) == []


def test_a_form_in_steps_is_filled_once_youre_applying():
    email_first = box(1, "Let's get started Next", "What's your email?")
    questions = box(1, "Application Questions Next", "Will you require sponsorship? *")
    job_page, apply_page = "https://acme.fa.oraclecloud.com/sites/CX/job/1", "https://acme.fa.oraclecloud.com/sites/CX/job/1/apply/email"
    assert application(email_first, job_page, trusted=True, applied=False) == []
    assert names(application(email_first, apply_page, trusted=True, applied=False)) == ["What's your email?"]
    assert names(application(questions, job_page, trusted=True, applied=True)) == names(questions)
    # Beside the form, a box for nothing but an email address is a mailing list, whatever it calls itself.
    assert names(application(APPLICATION + box(9, "", "Email"), apply_page, trusted=True, applied=True)) == names(APPLICATION)


def test_a_search_box_that_shares_the_page_with_the_form_is_left_out():
    loose = [F(0, 1, "input", "text", label="Search jobs"), F(0, 2, "input", "text", label="First name"), F(0, 3, "input", "email", label="Email"),
             F(0, 4, "input", "file", label="Resume")]
    assert names(application(loose, ACME, trusted=True, applied=False)) == ["First name", "Email", "Resume"]


def test_each_form_with_a_password_is_judged_by_itself():
    named, change = box(1, "Join", "First name", "Email", "Password"), box(2, "Save", "Password", "New password", "Repeat new password")
    assert names(sign_up(SIGN_IN + SIGN_UP)) == names(SIGN_UP) and names(sign_up(named)) == names(named)
    assert sign_up(SIGN_IN) == sign_up(change) == []
    assert sign_up(box(6, "Join our Talent Community Submit", "Full name", "Email", "Password")) == []
    for trusted in (False, True):  # past Apply, and at an address that says so
        assert application(SIGN_IN + SIGN_UP + named, f"{ACME}/apply/login", trusted, applied=True) == []
        assert names(application(SIGN_IN + IN_ONE, ACME, trusted, applied=False)) == names(IN_ONE)


def test_a_page_with_a_password_is_a_sign_in_unless_the_form_on_it_wants_it():
    page = Gist("Acme careers")
    assert is_sign_in(ACME, page, SIGN_IN) and is_sign_in(ACME, page, SIGN_IN + CONTACT, found=CONTACT)
    for form in (SIGN_UP, IN_ONE, APPLICATION):
        assert not is_sign_in(ACME, page, SIGN_IN + form, found=form)
    assert is_sign_in("https://accounts.google.com/signup", page, SIGN_UP, found=SIGN_UP)  # an account with Google, whatever job it's for


@pytest.mark.parametrize(("url", "applying"), [
    ("https://micron.eightfold.ai/careers/apply?pid=44273994", True), ("https://jobs.lever.co/x/1/apply", True),
    ("https://jobs.smartrecruiters.com/oneclick-ui/company/x", True), ("https://jobs.ashbyhq.com/x/1/application", True),
    ("https://acme.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/job/1", False),
    ("https://www.google.com/about/careers/applications/jobs/results/123-engineer", False), (ACME, False),
    (f"{ACME}?utm_campaign=google_jobs_apply&utm_source=google_jobs_apply", False),
])
def test_an_address_past_the_apply_button(url, applying):
    assert says_applying(url) is applying


# ------------------------------------------------------------------ what a page wants first (no browser)
def test_sign_in_pages_are_known_before_they_ask_for_the_password():
    email = [F(0, 0, "input", "email", label="Email or phone")]
    assert is_sign_in("https://accounts.google.com/v3/signin/identifier", Gist("Sign in - Google Accounts"), email)
    assert is_sign_in("https://careers.acme.test/login", Gist("Acme careers"), email)
    assert is_sign_in("https://careers.acme.test/x", Gist("Acme"), box(1, "", "Password"))
    assert not is_sign_in("https://acme.fa.oraclecloud.com/job/1/apply/email", Gist("Engineer", ("You don't need to have an account!",)), email)
    assert not is_sign_in("https://careers.acme.test/login/1", Gist("Apply"), APPLICATION)


def test_a_check_whether_youre_a_person_is_told_from_a_page_that_mentions_one():
    assert is_bot_check(Gist("Just a moment...", text="Performing security verification", length=200))
    assert is_bot_check(Gist("Acme careers", text="Access is temporarily restricted. We detected unusual activity", length=300))
    assert is_bot_check(Gist("acme.com", frames=("https://geo.captcha-delivery.com/captcha/?initialCid=1",)))  # the question is in a frame
    assert not is_bot_check(Gist("Security Engineer", text="You will build the security check at our gates. " * 40, length=9000,
                                 frames=("https://challenges.cloudflare.com/turnstile",)))


# ------------------------------------------------------------------ the next step (no browser)
def click(text, url="", idx=0, **kw):
    return Click(0, idx, text, url, link=bool(url), **kw)


@pytest.mark.parametrize("text", [
    "Apply", "Apply now ↗", "Apply on hcltech.com", "Apply on official portal →", "Apply for this job online", "Easy Apply", "Click here to apply",
    "Start your application", "Login to Apply", "Apply Manually", "Jetzt bewerben", "Postuler"])
def test_wordings_of_apply(text):
    assert is_apply(click(text), ACME)


@pytest.mark.parametrize("text", [
    "Apply with LinkedIn", "Autofill with Resume", "Use My Last Application", "Apply filters", "How to apply for this job", "Applied Materials",
    "Current employees apply here", "Apply later", "Should I Apply?", "1-Click Apply", "Applications closed", "I'm interested", "Ready to apply?"])
def test_wordings_that_only_look_like_it(text):
    assert not is_apply(click(text), ACME)


def test_im_interested_is_apply_on_smartrecruiters_only():
    assert is_apply(click("I'm interested"), "https://jobs.smartrecruiters.com/Acme/744000167807799")


def test_the_apply_buttons_of_other_jobs_are_passed_over():
    others = [click("Apply", f"http://jobsforfreshers.test/jobs/{x}", i, look="pill", heading=x.replace("-", " ")) for i, x in enumerate(("data-analyst", "hr-intern"), 5)]
    own = click("Apply Now", idx=1, heading="Quick details")
    assert next_step([*others, own], BLOG, COMPANY, ROLE) == Step("yours", own)  # a button on somebody else's page is left to you
    assert next_step(others, BLOG, COMPANY, ROLE) is None
    # One of a list, but it names this job.
    named = click("Apply", "http://jobsforfreshers.test/jobs/software-engineer", 9, look="pill")
    assert next_step([*others, named], BLOG, COMPANY, ROLE) == Step("go", named, named.url)


def test_on_the_companys_page_a_button_is_pressed_and_a_link_is_opened():
    menu, button = click("Apply", idx=0, menu=True), click("Apply Now", idx=3)
    assert next_step([menu, button], ACME, COMPANY, ROLE) == Step("press", button)
    away = click("Apply Now", "https://acme.wd5.myworkdayjobs.com/x/job/y_R1/apply", 4)
    assert next_step([menu, away], ACME, COMPANY, ROLE) == Step("press", away)  # as you would: some sites get ready on the press
    assert next_step([menu, away], ACME, COMPANY, ROLE, tried={Step("press", away).key}) is None


def test_where_one_press_can_be_the_whole_application_the_button_is_yours():
    easy, apply = click("Easy Apply", idx=1), click("Apply", idx=2)
    assert next_step([easy], ACME, COMPANY, ROLE) == Step("yours", easy)
    assert next_step([apply], "https://app.joinsuperset.com/students/jobs/1", COMPANY, ROLE) == Step("yours", apply)


def test_a_similar_title_is_another_job():
    """Hitachi's page for one job lists others with the same Apply button, one of them the "Senior Software Development Engineer"."""
    other = click("Apply Now", "https://careers.acme.test/senior-software-development-engineer/job/R152", 1, look="b", heading="Senior Software Development Engineer")
    third = click("Apply Now", "https://careers.acme.test/data-analyst/job/R153", 2, look="b", heading="Data Analyst")
    own = click("Apply Now", "https://jobs.smartrecruiters.com/Acme/744000144285159", 9, look="apply-button", heading="Software Engineer")
    assert next_step([other, third, own], ACME, COMPANY, "Software Engineer") == Step("press", own)
    assert next_step([other, third], ACME, COMPANY, "Software Engineer") is None


def test_a_listing_that_leads_no_further_than_the_careers_page_finds_the_job_there():
    careers = "https://www.acme.test/careers"
    home = click("Visit careers portal", careers, 1)
    assert next_step([home], BLOG, COMPANY, ROLE) == Step("go", url=careers)
    this, other = click("Software Engineer (Freshers) Noida", "https://www.acme.test/careers/se-1", 2), click("Senior Software Development Engineer", f"{careers}/x-2", 3)
    assert next_step([this, other], careers, COMPANY, ROLE) == Step("go", url=this.url)
    elsewhere = click("Software Engineer (Freshers)", "https://www.acme.test/careers/se-9", 4)
    assert next_step([this, other, elsewhere], careers, COMPANY, ROLE) is None  # in two offices: which one is yours to say
    assert next_step([this, other], ACME, COMPANY, ROLE) is None  # a job's own page lists others like it


def test_a_listing_that_leads_to_linkedin_is_left_to_you():
    linkedin = click("Apply Now", "https://in.linkedin.com/jobs/view/4440743864", 2)
    assert next_step([linkedin], BLOG, COMPANY, ROLE) == Step("yours", linkedin, linkedin.url)


# ------------------------------------------------------------------ in a real browser (JT_TEST_BROWSER=/path/to/edge)
BROWSER = os.environ.get("JT_TEST_BROWSER")
in_a_browser = pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")

COOKIES = """<div id="notice" style="position:fixed;inset:0;background:#0008;z-index:99"><div style="background:#fff;margin:200px">We use cookies.
  <button type="button" onclick="window.accepted = 1">Accept all</button>
  <button type="button" onclick="document.getElementById('notice').remove()">Reject all</button></div></div>"""
MAILING = """<form action="/subscribe" method="post" class="newsletter"><h3>Get jobs by email</h3><input id="mailing" type="email" placeholder="your@email.com">
  <button>Subscribe</button></form>"""
OTHERS = """<section><h2>Similar jobs</h2><div><h3>Data Analyst</h3><a class="pill" href="/jobs/data-analyst">Apply</a></div>
  <div><h3>HR Intern</h3><a class="pill" href="/jobs/hr-intern">Apply</a></div></section>"""
FORM = """<title>Apply | Acme</title><h1>Software Engineer (Freshers)</h1><form method="post" action="/send"><label>First name <input id="first"></label>
  <label>Last name <input id="last"></label><label>Email <input id="email" type="email"></label><label>Phone <input id="phone"></label>
  <label for="cv">Resume</label><input id="cv" type="file"><button>Submit application</button></form>""" + MAILING
JOB = "<title>Software Engineer (Freshers) | Acme</title><h1>Software Engineer (Freshers)</h1>" + COOKIES + """
  <nav><button aria-haspopup="true">Apply</button></nav><button type="button" onclick="window.open('/apply/2016168')">Apply now</button>""" + MAILING + OTHERS
LISTING = f"""<title>Acme Off Campus Drive 2027: Software Engineer</title><h1>Acme Off Campus Drive 2027: Software Engineer (Freshers)</h1>{MAILING}
  <dialog open><h3>Check your eligibility</h3><label>Click to upload your resume<input id="checker" type="file"></label><button type="button">Analyse my resume</button></dialog>
  <p>Use the button, or open the <a href="{ACME}">official Acme careers listing</a>.</p>{OTHERS}
  <form id="commentform" method="post" action="/comment"><h3>Leave a reply</h3><label>Name<input id="who"></label><label>Email<input id="mail"></label>
  <label>Comment<textarea id="said"></textarea></label><button>Post comment</button></form>"""
SITES = {"jobsforfreshers.test/acme-2027/": LISTING, "careers.acme.test/job/ACME2016168/Software-Engineer": JOB, "careers.acme.test/apply/2016168": FORM}


@pytest.fixture()
def helped(monkeypatch, tmp_path):
    """Start the helper on a made-up web: helped(pages, url) gives the web, the window's pages, the helper and its result."""
    monkeypatch.setattr(runner, "PATIENCE", 3.0)
    monkeypatch.setattr(runner, "LEADING_EVERY", 0.15)
    open_webs = []

    def start(pages, url=BLOG, **more):
        web = Web(pages)
        opened = window(web, BROWSER)
        ctx = opened.__enter__()
        open_webs.append((web, opened))
        cv = tmp_path / "cv.pdf"
        cv.write_bytes(b"%PDF-1.4 fake")
        payload = {"url": url, "company": COMPANY, "role": ROLE, "resume_pdf": str(cv), "cover_letter": None, "answers": [],
                   "profile": {"first_name": "Asha", "last_name": "Verma", "email": "asha@example.com", "phone": "+91 90000 00000"},
                   "yes_path": str(tmp_path / "yes"), **more}
        result = runner.new_result(url)
        helper = runner.Helper(payload, result, lambda: None)
        helper.start(ctx.new_page())
        helper.settle(ctx, limit=20)
        return web, ctx, helper, result

    yield start
    for web, opened in open_webs:
        opened.__exit__(None, None, None)
        web.close()


def settle_again(helper, ctx):
    """After you've done something: until the helper has gone on from there."""
    ctx.pages[-1].wait_for_timeout(700)
    helper.look_around(ctx)
    helper.settle(ctx, limit=20)


def filled_in(page):
    return page.evaluate("() => [first.value, last.value, email.value, phone.value, cv.files.length, document.getElementById('mailing').value]")


ALL_OF_IT = ["Asha", "Verma", "asha@example.com", "+91 90000 00000", 1, ""]


@in_a_browser
def test_from_a_job_blog_to_the_companys_form(helped):
    """Past the blog's boxes, the cookie notice, the menu called Apply and the other jobs, into the tab the form opens in."""
    web, ctx, _, result = helped(SITES)
    form = ctx.pages[-1]
    assert form.url == "http://careers.acme.test/apply/2016168" and filled_in(form) == ALL_OF_IT
    assert (result["state"], result["filled"], result["posting_url"]) == ("filled", 5, ACME)
    assert ctx.pages[0].evaluate("() => [window.accepted, document.getElementById('mailing').value]") == [None, ""]
    assert web.sent == [] and not [v for v in web.visited if "/jobs/" in v]


# ---- a form that anybody could have made: Google's can't be opened here, so this site stands for one
ANYFORM = "http://anyform.test/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/viewform"


@pytest.fixture()
def anyform(monkeypatch):
    """The made-up web with a site where anybody can make a form, and a blog that leads to one."""
    monkeypatch.setattr(job_pages, "FORMS", (*job_pages.FORMS, "anyform.test"))
    blog = f"<title>Acme Off Campus Drive 2027</title><h1>Software Engineer (Freshers)</h1><p>Apply Link: <a href='{ANYFORM}'>Click here</a></p>{MAILING}"
    return {"jobsforfreshers.test/acme-2027/": blog, ANYFORM.removeprefix("http://"): FORM}


NOTHING = ["", "", "", "", 0, ""]
PLAIN = FORM.replace(MAILING, "<input id='mailing' type='hidden'>")  # with a newsletter beside it, a stranger's form isn't taken for an application at all


def _yes(helper, ctx):
    """You press "It's theirs, fill it in" on the application's page."""
    helper.yes.touch()
    settle_again(helper, ctx)


@in_a_browser
def test_a_form_that_only_a_listing_leads_to_waits_until_you_say_its_theirs(helped, anyform):
    web, ctx, helper, result = helped(anyform)
    form = ctx.pages[-1]
    assert form.url == ANYFORM and filled_in(form) == NOTHING and (result["state"], result["asks"]) == ("waiting", True)
    assert "Is this form really Acme's?" in result["note"] and "anybody can make such a form" in result["note"]
    assert result["posting_url"] is None  # it isn't offered as the company's own posting
    assert "It's theirs" in form.inner_text("#jt-banner")
    helper.look_around(ctx)
    assert filled_in(form) == NOTHING
    _yes(helper, ctx)
    assert filled_in(form) == ALL_OF_IT and (result["state"], result["asks"], web.sent) == ("filled", False, [])
    form.evaluate("() => { history.pushState({}, '', '/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/formResponse'); document.querySelector('form').innerHTML += '<label>Father’s phone <input id=more></label>' }")
    settle_again(helper, ctx)
    assert result["state"] == "filled" and not result["asks"]  # its next step belongs to it


@in_a_browser
@pytest.mark.parametrize(("blog", "at", "stranger"), [
    ("<a href='http://quick-hiring.test/acme'>Apply now</a>", 0, "quick-hiring.test"),  # a page with a form of its own
    (f"<iframe src='{ANYFORM}'></iframe>", 1, "jobsforfreshers.test"),  # a form in a frame of the blog
])
def test_any_other_form_that_only_a_listing_leads_to_waits_too(helped, anyform, blog, at, stranger):
    _, ctx, _, result = helped({**anyform, "jobsforfreshers.test/acme-2027/": f"<h1>Software Engineer (Freshers)</h1>{blog}", "quick-hiring.test/acme": PLAIN,
                                ANYFORM.removeprefix("http://"): PLAIN})
    assert result["asks"] and f"doesn't know {stranger} as theirs" in result["note"] and filled_in(ctx.pages[-1].frames[at]) == NOTHING


@in_a_browser
def test_a_way_to_the_companys_own_page_comes_before_a_strangers_form(helped):
    blog = f"<h1>Software Engineer (Freshers)</h1>{PLAIN}<p>Apply Link: <a href='{ACME}'>Click here</a></p>"
    web, ctx, _, result = helped({**SITES, "jobsforfreshers.test/acme-2027/": blog})
    assert filled_in(ctx.pages[-1]) == ALL_OF_IT and (result["state"], result["filled"], web.sent) == ("filled", 5, [])


@in_a_browser
@pytest.mark.parametrize(("start", "more"), [
    (ACME, {}),  # the company's own page leads there
    (ANYFORM, {"yours": True}),  # you gave the link
])
def test_a_form_that_the_company_or_you_lead_to_is_filled_in_at_once(helped, anyform, start, more):
    pages = {**anyform, "careers.acme.test/job/ACME2016168/Software-Engineer": f"<h1>Software Engineer (Freshers)</h1><a href='{ANYFORM}'>Apply now</a>"}
    _, ctx, _, result = helped(pages, start, **more)
    assert filled_in(ctx.pages[-1]) == ALL_OF_IT and (result["state"], result["asks"]) == ("filled", False)


@in_a_browser
@pytest.mark.parametrize(("start", "site", "asks"), [
    (BLOG, "accounts.test", True), (ACME, "accounts.test", False),
    (BLOG, "accounts.acme.test", True),  # as accounts.google.com is, for a job at Google
])
def test_a_sign_in_on_the_way_to_a_form_changes_nothing_about_whose_it_is(helped, anyform, monkeypatch, start, site, asks):
    monkeypatch.setattr(forms, "_SIGN_IN_SITES", (site,))
    door = f"http://{site}/signin"
    lead = f"<h1>Software Engineer (Freshers)</h1><a href='{ANYFORM}'>Apply now</a>"
    pages = {"jobsforfreshers.test/acme-2027/": lead, "careers.acme.test/job/ACME2016168/Software-Engineer": lead,
             ANYFORM.removeprefix("http://"): f"-> {door}", f"{site}/signin": "<title>Sign in</title><label>Email<input id='email' type='email'></label>",
             "anyform.test/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/open": FORM}
    _, ctx, helper, result = helped(pages, start)
    assert "Sign in or create your account" in result["note"] and ctx.pages[-1].input_value("#email") == ""
    ctx.pages[-1].goto("http://anyform.test/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/open")  # you have
    settle_again(helper, ctx)
    assert (result["asks"], filled_in(ctx.pages[-1])) == ((True, NOTHING) if asks else (False, ALL_OF_IT))


@in_a_browser
def test_an_answer_counts_for_the_form_it_was_asked_about(helped, anyform, tmp_path):
    (tmp_path / "yes").touch()  # left over from another form
    pages = {**anyform, "anyform.test/forms/d/e/9ZZZpQLSc3K8zCRIt7hN5y8cIlTd/viewform": FORM}
    _, ctx, helper, result = helped(pages)
    assert result["asks"] and filled_in(ctx.pages[-1]) == NOTHING
    ctx.pages[-1].goto(BLOG)  # you go back to the blog, and to another form from there
    settle_again(helper, ctx)
    ctx.pages[-1].goto("http://anyform.test/forms/d/e/9ZZZpQLSc3K8zCRIt7hN5y8cIlTd/viewform")
    settle_again(helper, ctx)
    assert result["asks"] and filled_in(ctx.pages[-1]) == NOTHING


@in_a_browser
def test_a_button_on_a_listing_is_yours_and_then_it_goes_on(helped):
    """On a job board, pressing Apply can be the application itself, so the helper points at it instead."""
    pages = {**SITES, "jobsforfreshers.test/acme-2027/": f"""<h1>Software Engineer (Freshers) at Acme</h1>{OTHERS}{MAILING}
      <aside><h2>Quick details</h2><button type="button" id="own" onclick="window.pressed = 1; window.open('{ACME}')">Apply Now</button></aside>"""}
    web, ctx, helper, result = helped(pages)
    blog = ctx.pages[0]
    assert result["state"] == "waiting" and "Press “Apply Now” yourself" in result["note"] and result["filled"] == 0
    assert blog.evaluate("() => [window.pressed, own.style.outline !== '', document.getElementById('mailing').value]") == [None, True, ""]
    blog.click("#own")  # you do
    settle_again(helper, ctx)
    assert filled_in(ctx.pages[-1]) == ALL_OF_IT and result["state"] == "filled" and web.sent == []


@in_a_browser
def test_a_site_that_forbids_automated_tools_is_opened_and_left_alone(helped, monkeypatch):
    monkeypatch.setattr(blocked_sites, "HANDS_OFF", ("jobsforfreshers.test",))
    read = []
    monkeypatch.setattr(runner, "gist", lambda page, real=runner.gist: read.append(page.url) or real(page))
    web, ctx, helper, result = helped(SITES)
    assert result["state"] == "waiting" and "terms don't allow automated tools" in result["note"] and read == []
    ctx.pages[0].click("a[href*=acme]")  # you follow its link
    settle_again(helper, ctx)
    assert filled_in(ctx.pages[-1]) == ALL_OF_IT and web.sent == []


@in_a_browser
def test_a_check_whether_youre_a_person_is_waited_out(helped):
    gate = "<title>Just a moment...</title><h1>careers.acme.test</h1><p>Performing security verification</p><button type='button' id='me' onclick=\"location='/job/ACME2016168/open'\">Verify you are human</button>"
    pages = {**SITES, "careers.acme.test/job/ACME2016168/Software-Engineer": gate, "careers.acme.test/job/ACME2016168/open": JOB}
    _, ctx, helper, result = helped(pages, ACME)
    assert result["state"] == "waiting" and "whether you're a person" in result["note"] and ctx.pages[0].url == ACME
    assert result["open_url"] == ACME  # a site can keep asking: then your own browser is the way
    ctx.pages[0].click("#me")  # you answer it
    settle_again(helper, ctx)
    assert filled_in(ctx.pages[-1]) == ALL_OF_IT and (result["state"], result["open_url"]) == ("filled", None)


@in_a_browser
def test_sign_in_is_yours_even_when_it_asks_for_the_email_first(helped):
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><a href='/login?next=job'>Apply now</a>",
             "careers.acme.test/login": "<title>Sign in</title><h1>Sign in</h1><label>Email<input id='email' type='email'></label><button type='button' onclick=\"location='/apply/2016168'\">Next</button>",
             "careers.acme.test/apply/2016168": FORM}
    _, ctx, helper, result = helped(pages, ACME)
    assert "Sign in or create your account" in result["note"] and ctx.pages[0].input_value("#email") == ""
    ctx.pages[0].click("button")
    settle_again(helper, ctx)
    assert filled_in(ctx.pages[0]) == ALL_OF_IT


# ---- a new account on the way: Siemens' first step, made up again from its fields
STEP_1 = """<title>Register | Careers Marketplace</title><h1>Software Engineer (Freshers)</h1><p>Login / Registration 1, Profile information 2, Questions 3</p>
  <form method="post" action="/send" class="form--step1 tpt_wizard"><h3>Profile Information</h3><label for="email">Email *</label><input id="email" type="email">
  <label for="p1">*</label><input id="p1" type="password"><label for="p2">Password confirmation *</label><input id="p2" type="password">
  <label for="first">First Name *</label><input id="first"><label for="last">Last Name *</label><input id="last"><label for="phone">Phone Number *</label><input id="phone" type="tel">
  <label for="land">Country / Region of residence *</label><select id="land"><option>Select a country<option>British Indian Ocean Territory<option>India</select>
  <label for="state">State / Province / County *</label><input id="state"><label for="city">City *</label><input id="city">
  <h3>Work experience</h3><label for="job">Job Title</label><input id="job"><label for="firm">Company</label><input id="firm"><label for="what">Description</label><textarea id="what"></textarea>
  <label for="where">Location</label><input id="where"><label for="now">Is current position?</label><select id="now"><option>Select an option<option>Yes<option>No</select>
  <h3>Education details</h3><label for="school">School</label><input id="school"><label for="campus">Location</label><input id="campus">
  <label for="ask">How would you store passwords?</label><input id="ask">
  <label for="cv">CV / Resume *</label><input id="cv" type="file"><label><input id="terms" type="checkbox" required> I agree to the terms *</label><button>Next</button></form>"""
ASHA = {"first_name": "Asha", "last_name": "Verma", "email": "asha@example.com", "phone": "+91 90000 00000", "city": "Noida", "country": "India", "college": "Example University",
        "current_title": "Technology Intern"}


@in_a_browser
def test_an_application_that_wants_a_password_as_well_is_filled_in_and_the_password_is_yours(helped):
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><button type='button' onclick=\"location='/Register'\">Apply now</button>",
             "careers.acme.test/Register": STEP_1,
             "careers.acme.test/review": "<h1>Software Engineer (Freshers)</h1><p>Step 4: review.</p><button type='button' onclick='window.pressed = 1'>Apply</button>"}
    answers = [{"question": "Password", "answer": "never this"}, {"question": "How would you store passwords?", "answer": "Hashed"}]
    web, ctx, helper, result = helped(pages, ACME, profile=ASHA, answers=answers)
    page = ctx.pages[0]
    assert page.evaluate("() => [email.value, first.value, last.value, phone.value, land.value, city.value, school.value, cv.files.length, terms.checked]") == [
        "asha@example.com", "Asha", "Verma", "+91 90000 00000", "India", "Noida", "Example University", 1, False]
    # Where the employer or the school is, it doesn't know, and "No" isn't what "Technology Intern" says.
    assert page.evaluate("() => [p1.value, p2.value, where.value, campus.value, now.value, state.value]") == ["", "", "", "", "Select an option", ""]
    assert page.input_value("#ask") == "Hashed"  # a question about passwords isn't one
    assert (result["state"], web.sent) == ("filled", [])
    assert {"Password", "Password confirmation *", "State / Province / County *", "I agree to the terms *"} <= set(result["needs_input"])
    assert page.evaluate("() => [p1, p2, state].map(e => e.style.outline !== '')") == [True] * 3
    page.evaluate("() => { for (const p of [p1, p2]) { p.type = 'text'; p.value = 'my own secret' } }")  # you type it, and have the page show it
    settle_again(helper, ctx)
    assert "secret" not in json.dumps(result) and "secret" not in str(fields(page, COMPANY))
    assert page.evaluate("() => [p1.value, p2.value]") == ["my own secret"] * 2
    page.goto("http://careers.acme.test/review")
    settle_again(helper, ctx)
    assert page.evaluate("() => window.pressed") is None  # the last step is yours, whatever its button is called


# In no form element, with a box to leave empty, one you can't see, and two that are just like the application's.
ACCOUNT = """<title>Acme careers</title><h2>Create Account</h2><label>First name <input id="first"></label><label>Email <input id="email" type="email"></label>
  <div><label for="p1">Password *</label><input id="p1" type="password"></div><div><label for="p2">Verify New Password *</label><input id="p2" type="password"></div>
  <div><label for="trap">Enter website. This input is for robots only, do not enter if you're human.</label><input id="trap" name="website"></div>
  <div style="position:absolute;left:-9999px"><label for="away">Phone</label><input id="away"></div>
  <button type="button" onclick="location='/job/ACME2016168/Software-Engineer?in=1'">Create Account</button>"""
AT_THE_JOB = "location='/job/ACME2016168/Software-Engineer?in=1'"


@in_a_browser
@pytest.mark.parametrize("then", [AT_THE_JOB, "window.open('/job/ACME2016168/Software-Engineer?in=1')", "location='/verify'"])
def test_after_a_new_account_it_goes_on_to_the_application(helped, then):
    """The site sends you back to the job, in the same tab, in one of its own, or after asking for a code that it emailed."""
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": """<h1>Software Engineer (Freshers)</h1>
               <button type="button" onclick="location = location.search ? '/apply/2016168' : '/account'">Apply now</button>""",
             "careers.acme.test/account": ACCOUNT.replace(AT_THE_JOB, then), "careers.acme.test/apply/2016168": FORM,
             "careers.acme.test/verify": f"<h1>Check your email</h1><label for='code'>Verification code *</label><input id='code'><button type='button' onclick=\"{AT_THE_JOB}\">Continue</button>"}
    web, ctx, helper, result = helped(pages, ACME, profile={**ASHA, "portfolio_url": "https://asha.example.com"})
    page = ctx.pages[0]
    assert page.evaluate("() => [first.value, email.value, p1.value, p2.value, trap.value, away.value]") == ["Asha", "asha@example.com", "", "", "", ""]
    assert (result["state"], result["filled"]) == ("waiting", 0) and "Create your account on careers.acme.test" in result["note"] and "Choose the password" in result["note"]
    assert "Password * · Verify New Password *" in page.inner_text("#jt-banner")
    page.click("button")  # you choose one, and press the button
    settle_again(helper, ctx)
    if page.url.endswith("/verify"):
        page.click("button")
        settle_again(helper, ctx)
    form = ctx.pages[-1]
    assert form.url.endswith("/apply/2016168") and filled_in(form) == ALL_OF_IT and (result["state"], web.sent) == ("filled", [])


@in_a_browser
def test_it_goes_on_in_the_tab_where_it_filled_something_in(helped):
    """The next step can open in a tab of its own. A check there is announced, and one in the tab you've left isn't."""
    gate = "<title>Just a moment...</title><p>Performing security verification</p>"
    _, ctx, helper, result = helped({"careers.acme.test/job/ACME2016168/Software-Engineer": FORM, "careers.acme.test/next": FORM, "careers.acme.test/gate": gate}, ACME)
    ctx.new_page().goto("http://careers.acme.test/next")
    settle_again(helper, ctx)
    ctx.pages[0].goto("http://careers.acme.test/gate")
    settle_again(helper, ctx)
    assert (result["state"], result["filled"]) == ("filled", 10)
    ctx.pages[1].goto("http://careers.acme.test/gate")
    settle_again(helper, ctx)
    assert result["state"] == "waiting" and "whether you're a person" in result["note"]


@in_a_browser
@pytest.mark.parametrize(("page", "typed"), [
    # A sign-in whose button only says "Continue", at an address that speaks of applying.
    ("<form><label>Email<input id='email'></label><label>Password<input type='password'></label><button type='button'>Continue</button></form>", ["", ""]),
    # The same beside a form for a new account.
    ("""<form><label>Email<input id='email'></label><label>Password<input type='password'></label><button type='button'>Continue</button></form>
      <form><h3>New here?</h3><label>First name<input id='first'></label><label>Email<input id='mail'></label><label>Password<input type='password'></label></form>""", ["", "Asha"]),
])
def test_a_sign_in_stays_yours_also_beside_a_sign_up(helped, page, typed):
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><a href='/job/1/apply/account'>Apply now</a>",
             "careers.acme.test/job/1/apply/account": f"<title>Acme</title>{page}"}
    _, ctx, _, result = helped(pages, ACME)
    assert ctx.pages[0].evaluate("() => [email.value, document.getElementById('first')?.value || '']") == typed
    assert result["state"] == "waiting" and ("Create your account" if typed[1] else "Sign in or create your account") in result["note"]
    assert ctx.pages[0].evaluate("() => [...document.querySelectorAll('[type=password]')].map(e => e.value).join('')") == ""


@in_a_browser
@pytest.mark.parametrize(("site", "form", "said"), [
    ("quick-hiring.test", ACCOUNT, "Sign in or create your account on quick-hiring.test yourself"),  # only a listing leads to it
    ("quick-hiring.test", STEP_1, "doesn't know quick-hiring.test as theirs"),
    ("accounts.acme.test", STEP_1, "Sign in or create your account on accounts.acme.test yourself"),  # it does nothing but sign you in, as accounts.google.com does for a job at Google
])
def test_a_strangers_sign_up_gets_nothing(helped, monkeypatch, site, form, said):
    monkeypatch.setattr(forms, "_SIGN_IN_SITES", ("accounts.acme.test",))
    pages = {"jobsforfreshers.test/acme-2027/": f"<h1>Software Engineer (Freshers)</h1><a href='http://{site}/join'>Apply now</a>", f"{site}/join": form}
    web, ctx, _, result = helped(pages, profile=ASHA)
    page = ctx.pages[-1]
    assert page.url == f"http://{site}/join" and said in result["note"] and page.input_value("#email") == "" and web.sent == []


@in_a_browser
def test_after_a_sign_in_it_presses_only_what_is_about_this_job(helped):
    """Many sites send you to a page of their own first, with other jobs on it."""
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><a href='/login'>Apply now</a>",
             "careers.acme.test/login": "<title>Sign in</title><label>Password<input type='password'></label><button type='button' onclick=\"location='/home'\">Sign in</button>",
             "careers.acme.test/home": "<h1>Welcome back</h1><h2>Data Analyst</h2><button type='button' onclick='window.pressed = 1'>Apply now</button>"}
    _, ctx, helper, result = helped(pages, ACME)
    ctx.pages[0].click("button")
    settle_again(helper, ctx)
    assert ctx.pages[0].url.endswith("/home") and ctx.pages[0].evaluate("() => window.pressed") is None


@in_a_browser
def test_the_no_of_a_privacy_statement_is_not_a_cookie_notice(helped):
    form = """<h1>Apply: Software Engineer (Freshers)</h1><div><p>Data privacy consent: may we keep your data?</p><button type="button" onclick="window.said = 'yes'">Accept</button>
      <button type="button" onclick="window.said = 'no'">Decline</button></div><label>First name<input id="first"></label><label>Email<input id="email"></label>
      <label>Resume<input id="cv" type="file"></label><footer><a href="/cookies">Cookie policy</a></footer>"""
    _, ctx, _, result = helped({"careers.acme.test/job/ACME2016168/Software-Engineer": form}, ACME)
    assert result["filled"] == 3 and ctx.pages[0].evaluate("() => window.said") is None


@in_a_browser
def test_the_forms_email_is_filled_though_the_job_alert_has_one_just_like_it(helped):
    alert = "<form class='alert'><h3>Job alerts</h3><label for='email'>Email</label><input id='email' type='email'><button>Send me jobs</button></form>"
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": f"<h1>Software Engineer (Freshers)</h1>{alert}<a href='/apply/2016168'>Apply now</a>",
             "careers.acme.test/apply/2016168": "<h1>Apply</h1><form><label for='first'>First name</label><input id='first'><label for='email'>Email</label><input id='email' type='email'></form>"}
    _, ctx, _, result = helped(pages, ACME)
    assert ctx.pages[0].evaluate("() => [first.value, email.value]") == ["Asha", "asha@example.com"]


@in_a_browser
def test_an_upload_button_is_known_by_the_words_above_it(helped):
    """Cisco's says only "Upload from PC", and Workable's nothing at all. Another one, for a cover letter, isn't for the resume."""
    form = """<h1>Apply: Software Engineer (Freshers)</h1><form><section><p>Make it easier by uploading your resume or CV.</p><p>DOC, DOCX, PDF or TXT</p>
      <div><button type="button">Dropbox</button><label>Upload from PC<input id="cv" type="file" style="display:none"></label></div></section>
      <section><p>Cover letter</p><label>Upload from PC<input id="letter" type="file" style="display:none"></label></section>
      <label>First name<input id="first"></label><label>Email<input id="email"></label></form>"""
    _, ctx, _, result = helped({"careers.acme.test/job/ACME2016168/Software-Engineer": form}, ACME)
    assert ctx.pages[0].evaluate("() => [cv.files.length, letter.files.length, first.value, email.value]") == [1, 0, "Asha", "asha@example.com"]


@in_a_browser
def test_a_way_that_ends_at_linkedin_says_so_and_touches_nothing(helped, monkeypatch):
    monkeypatch.setattr(blocked_sites, "NO_FETCH", ("linked.test",))
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><a href='/go'>Apply now</a>",
             "careers.acme.test/go": "-> http://www.linked.test/jobs/view/1", "www.linked.test/jobs/view/1": FORM}
    _, ctx, _, result = helped(pages, ACME)
    assert result["state"] == "waiting" and "doesn't allow automated tools" in result["note"]
    assert result["open_url"] == "http://www.linked.test/jobs/view/1"
    assert ctx.pages[0].evaluate("() => [first.value, !!document.getElementById('jt-banner')]") == ["", False]


@in_a_browser
def test_a_window_that_cant_open_says_so(tmp_path, monkeypatch):
    payload = {"url": ACME, "company": COMPANY, "role": ROLE, "result_path": str(tmp_path / "r.json"), "profile_dir": str(tmp_path / "p"), "headless": True,
               "executable_path": str(tmp_path / "no-browser-here.exe")}
    result = runner.run(payload, wait_for_close=False)
    assert result["state"] == "ended" and "didn't open" in result["error"] and result["filled"] == 0

    def taken(p, payload):  # Edge's own words, when the last window is still open
        raise RuntimeError("BrowserType.launch_persistent_context: Opening in existing browser session.")

    monkeypatch.setattr(runner, "_browser", taken)
    assert "still open. Close it" in runner.run(payload, wait_for_close=False)["error"]


@in_a_browser
def test_a_box_that_was_there_before_apply_is_not_the_application(helped):
    """Orange's page has a job-alert form of its own, in words the helper doesn't know, and Apply opens the form on the same page."""
    alerts = "<div><p>Recevez nos offres</p><label>Adresse e-mail<input id='mailing'></label><label>Prénom<input name='first name' id='prenom'></label><label><input type='checkbox' required> J'accepte *</label></div>"
    page = f"""<h1>Software Engineer (Freshers)</h1>{alerts}<button type="button" onclick="setTimeout(() => {{ document.getElementById('here').hidden = false }}, 900)">Postuler</button>
      <div id="here" hidden><label>Résumé<input id="cv" type="file"></label><label>First name<input id="first"></label><label>Phone<input id="phone"></label></div>"""
    _, ctx, _, result = helped({"careers.acme.test/job/ACME2016168/Software-Engineer": page}, ACME)
    assert ctx.pages[0].evaluate("() => [first.value, phone.value, mailing.value, prenom.value]") == ["Asha", "+91 90000 00000", "", ""]
    assert result["needs_input"] == [] and result["state"] == "filled"


@in_a_browser
@pytest.mark.parametrize(("page", "said"), [
    ("<h1>Software Engineer</h1><p>Sorry, this job has expired.</p><a href='/jobs/other'>Apply now</a>", "isn't open any more"),
    ("<title>Access Denied</title><p>You don't have permission to access this server.</p>", "refuses this browser window"),
    ("<h1>Software Engineer (Freshers)</h1><a href='http://127.0.0.1:1/form' target='_self'>Apply now</a>", "can't be reached"),
    ("<h1>Software Engineer (Freshers)</h1><form action='/apply' method='post'><button>Apply now</button></form>", "Press “Apply now” yourself"),
    ("<h1>Software Engineer (Freshers)</h1><p>Write to us.</p>" + MAILING, "No Apply button"),
])
def test_it_says_why_it_stops(helped, page, said):
    web, _, _, result = helped({"careers.acme.test/job/ACME2016168/Software-Engineer": page}, ACME)
    assert result["state"] == "waiting" and said in result["note"] and result["filled"] == 0
    assert "careers.acme.test/jobs/other" not in web.visited


@in_a_browser
def test_a_form_inside_a_frame_or_a_component_is_filled_too(helped, monkeypatch):
    """Greenhouse's form sits in a frame of the company's page; SmartRecruiters' fields in components that keep to themselves."""
    monkeypatch.setattr(job_pages, "PLATFORMS", ("ats.test",))
    parts = """<title>Apply</title><body><script>for (const [id, label, type] of [['first', 'First name', 'text'], ['last', 'Last name', 'text'], ['email', 'Email', 'email'], ['cv', 'Resume', 'file']]) {
        const host = document.createElement('div'); document.body.append(host);
        host.attachShadow({mode: 'open'}).innerHTML = `<label for="${id}">${label}</label><input id="${id}" type="${type}">`; }</script>"""
    pages = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><iframe src='http://boards.ats.test/embed' width='600' height='500'></iframe><iframe src='http://ads.test/'></iframe>",
             "boards.ats.test/embed": parts, "ads.test/": FORM}
    _, ctx, _, result = helped(pages, ACME)
    frames = {f.url: f for f in ctx.pages[0].frames}
    assert frames["http://boards.ats.test/embed"].evaluate("() => [...document.querySelectorAll('div')].map(d => d.shadowRoot.querySelector('input')).map(i => i.type === 'file' ? i.files.length : i.value)") \
        == ["Asha", "Verma", "asha@example.com", 1]
    assert result["filled"] == 4 and frames["http://ads.test/"].evaluate("() => first.value") == ""
