"""Some sites want an account before they take an application, or in the middle of it. The helper fills in the form for that, and
leaves the password, the terms and the button to you. A sign-in is all yours, and so is a stranger's sign-up."""

import json

import pytest

from app.autofill import forms
from app.autofill.page import fields

from .made_up_web import ACME, ALL_OF_IT, COMPANY, FORM, filled_in, in_a_browser, settle_again


def a_list(name: str, label: str, *options: str) -> str:
    """A list of the site's own, as Siemens has them: what it shows is a part of its name, and its options come once it's open."""
    return (f"""<div><span id="{name}-of">{label}</span><div id="{name}" role="combobox" tabindex="0" aria-haspopup="listbox" aria-labelledby="{name}-of {name}"
      onclick="this.nextElementSibling.hidden = false">Select an option</div><ul role="listbox" hidden>"""
            + "".join(f"""<li role="option" onclick="{name}.textContent = this.textContent; this.parentElement.hidden = true">{o}</li>""" for o in options) + "</ul></div>")


# The first step of Siemens' application, as it was read on 28 Dec 2026: its labels, its kinds of fields, and which it insists on.
STEP_1 = """<title>Register | Careers Marketplace</title><h1>Software Engineer (Freshers)</h1><p>Login / Registration 1, Profile information 2, Questions 3</p>
  <form method="post" action="/send" class="form--step1 tpt_wizard"><h3>Profile Information</h3>
  <label for="called">Title</label><select id="called"><option>Select a title<option>Miss/Mrs.<option>Mr.</select><label for="email">Email *</label><input id="email" type="email">
  <label for="p1">*</label><input id="p1" type="password"><label for="p2">Password confirmation *</label><input id="p2" type="password">
  <label for="first">First Name *</label><input id="first"><label for="last">Last Name *</label><input id="last"><label for="phone">Phone Number *</label><input id="phone" type="tel">
  <label for="site">Website</label><input id="site">""" + a_list("citizen", "Country/Region of citizenship *", "British Indian Ocean Territory", "India") + """
  <label for="land">Country / Region of residence *</label><select id="land"><option>Select a country<option>British Indian Ocean Territory<option>India</select>
  <label for="state">State / Province / County *</label><input id="state"><label for="city">City *</label><input id="city">
  <label for="street">Street address *</label><input id="street"><label for="post">Postal Code *</label><input id="post">
  <label for="last_job">Current / Last position title *</label><input id="last_job">""" + a_list("sex", "Gender", "Female", "Male") + a_list("skills", "Skills", "C++", "Python") + """
  <h3>Work experience</h3><label for="job">Job Title</label><input id="job"><label for="firm">Company</label><input id="firm"><label for="what">Description</label><textarea id="what"></textarea>
  <label for="where">Location</label><input id="where"><label for="since">Start Date</label><input id="since" type="month"><label for="till">End Date</label><input id="till" type="month">
  <label for="now">Is current position?</label><select id="now"><option>Select an option<option>Yes<option>No</select>
  <h3>Education details</h3><label for="school">School</label><input id="school"><label for="degree">Degree</label><input id="degree"><label for="major">Major</label><input id="major">
  <label for="begun">Start Date</label><input id="begun" type="date"><label for="done">End Date</label><input id="done" type="date"><label for="campus">Location</label><input id="campus">
  <label for="ask">How would you store passwords?</label><input id="ask">
  <label for="cv">CV / Resume *</label><input id="cv" type="file"><label for="letter">Cover Letter</label><input id="letter" type="file">
  <label for="tongue">Please choose your notification language *</label><select id="tongue"><option>Select an option<option>Czech<option>Dutch<option>English</select>
  <fieldset><legend>Visibility as candidate *</legend><label><input type="radio" name="seen" id="all"> For all recruiters</label>
  <label><input type="radio" name="seen" id="one"> Only for this job</label></fieldset>
  <label><input id="terms" type="checkbox" required> I agree to the terms *</label><button>Next</button></form>"""
ASHA = {"first_name": "Asha", "last_name": "Verma", "email": "asha@example.com", "phone": "+91 90000 00000", "city": "Noida", "country": "India", "college": "Example University",
        "current_title": "Technology Intern"}


WIZARD = {"careers.acme.test/job/ACME2016168/Software-Engineer": "<h1>Software Engineer (Freshers)</h1><button type='button' onclick=\"location='/Register'\">Apply now</button>",
          "careers.acme.test/Register": STEP_1,
          "careers.acme.test/review": "<h1>Software Engineer (Freshers)</h1><p>Step 4: review.</p><button type='button' onclick='window.pressed = 1'>Apply</button>"}


@in_a_browser
def test_everything_a_form_insists_on_is_filled_in_but_the_password_and_the_terms(helped):
    """Kush, 29 Dec 2026: "i want you to fill everything necessary except the passwords". Nine boxes had been left on this step."""
    details = {**ASHA, "street": "12 Example Road", "state": "Uttar Pradesh", "postal_code": "201301", "citizenship": "India", "gender": "Female", "birth_date": "2005-03-04"}
    web, ctx, _, result = helped(WIZARD, ACME, profile=details, answers=[{"question": "Visibility as candidate", "answer": "Only for this job"}])
    page = ctx.pages[0]
    assert result["needs_input"] == ["Password", "Password confirmation *", "I agree to the terms *"]
    assert page.evaluate("() => [citizen.textContent, land.value, state.value, city.value, street.value, post.value, last_job.value]") == [
        "India", "India", "Uttar Pradesh", "Noida", "12 Example Road", "201301", "Technology Intern"]
    assert page.evaluate("() => [cv.files.length, letter.files.length, tongue.value, all.checked, one.checked, terms.checked]") == [1, 0, "English", False, True, False]
    # What it doesn't insist on: your gender is yours to give, and a job on the CV isn't begun with a title alone.
    assert page.evaluate("() => [sex.textContent, job.value, firm.value, where.value, now.value]") == ["Select an option", "", "", "", "Select an option"]
    assert result["left_alone"] == ["Gender"] and page.evaluate("() => [p1.value, p2.value]") == ["", ""] and web.sent == []


@in_a_browser
def test_an_application_that_wants_a_password_as_well_is_filled_in_and_the_password_is_yours(helped):
    answers = [{"question": "Password", "answer": "never this"}, {"question": "How would you store passwords?", "answer": "Hashed"}]
    web, ctx, helper, result = helped(WIZARD, ACME, profile=ASHA, answers=answers)
    page = ctx.pages[0]
    assert page.evaluate("() => [email.value, first.value, last.value, phone.value, land.value, city.value, school.value, cv.files.length, terms.checked]") == [
        "asha@example.com", "Asha", "Verma", "+91 90000 00000", "India", "Noida", "Example University", 1, False]
    # Where the employer or the school is, it doesn't know, and "No" isn't what "Technology Intern" says.
    assert page.evaluate("() => [p1.value, p2.value, where.value, campus.value, now.value, state.value]") == ["", "", "", "", "Select an option", ""]
    assert page.input_value("#ask") == "Hashed"  # a question about passwords isn't one
    assert (result["state"], web.sent) == ("filled", [])
    assert {"Password", "Password confirmation *", "State / Province / County *", "Country/Region of citizenship *", "I agree to the terms *"} <= set(result["needs_input"])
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
