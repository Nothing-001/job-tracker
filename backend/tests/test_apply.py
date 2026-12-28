import json
import os
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from app import job_pages
from app.autofill import hands, runner
from app.autofill.page import fields as fields_of
from app.autofill.planner import FieldInfo as F
from app.autofill.planner import plan_fill
from app.autofill.questions import classify, match_answer, pick_option
from app.autofill.runner import run
from app.blocked_sites import blocked_host
from app.llm import get_llm
from app.main import app
from app.models import JobPosting, ResumeVersion, utcnow

from .conftest import FakeLLM, register

PROFILE = {"first_name": "Kush", "last_name": "Sharma", "email": "kush@example.com", "phone": "+91 98765 43210",
           "linkedin_url": "https://linkedin.com/in/kush", "country": "India", "work_authorized": True,
           "needs_sponsorship": False, "willing_to_relocate": None, "expected_ctc": ""}
ANSWERS = [{"question": "Why do you want to work here?", "answer": "The role matches my RL and systems work."}]


# ------------------------------------------------------------------ planner (pure)
def test_classify_labels():
    assert classify("First Name *") == "first_name"
    assert classify("", name="urls[GitHub]") == "github_url"
    assert classify("Expected CTC (in LPA)") == "expected_ctc"
    assert classify("Are you legally authorized to work in India?") == "work_authorized"
    assert classify("Current / Last position title *") == "current_title" and classify("Current or most recent employer") == "current_company"
    for sensitive in ("Gender identity", "Disability status", "Veteran status", "Do you hold dual nationality?", "What is your age?"):
        assert classify(sensitive) == "sensitive", sensitive
    for yours in ("Aadhaar number", "Passport No. *", "PAN", "Enter the PIN code sent to your phone", "Verification code *", "The code we emailed to you", "OTP"):
        assert classify(yours) == "yours", yours


@pytest.mark.parametrize(("key", "labels"), [
    ("street", ("What is your legal mailing address? *", "Current Address (Street Address)? *", "Home Address (Street, City, State, Zip) *", "Please fill out your current residence address  *",
                "Please enter your full address here. *", "Street address *", "Address Line 1", "Address", "Permanent Address *", "Street / House number", "Mailing address")),
    ("state", ("Current Address (State)? *", "What state are you currently located in?  *", "State / Province / County *", "State", "State/Province*", "Home State", "Province or Territory", "State or Union Territory")),
    ("postal_code", ("Zip Code (Current Location) *", "What is the zip code of your primary residence? *", "Postal Code *", "ZIP / Postal Code", "Zip or Postal Code", "PIN code", "Pincode", "Postcode", "Zip")),
    ("citizenship", ("Country/Region of citizenship *", "Nationality *", "Citizenship", "Please select your nationality", "Country of Citizenship")),
    ("gender", ("Gender *", "Sex")),
    ("birth_date", ("Date of birth *", "DOB", "Date of Birth (DD/MM/YYYY) *", "Birthdate")),
    ("language", ("Please choose your notification language *", "Preferred language", "Language for communication")),
    ("email", ("Email address *",)),
    ("full_name", ("Name *", "Full Name", "What is your full legal name? *", "First and last name *")),
    ("country", ("Country / Region of residence *", "What is your current country of residence? *")),
    ("first_name", ("Preferred Name *", "First name")),
    ("city", ("Current Address (City)? *", "Place of residence city *", "City *", "Current Location *", "What is your current location ? *", "Where are you currently located? *", "In what city and state is your primary residence?")),
    ("current_company", ("Please share the name of your current firm. *", "Who is your current (or most recent) employer? *", "Most Recent Employer *", "What is current/ last payroll company name? *")),
    ("current_title", ("Current Designation *", "What is your current (or most recent) title? *", "Most Recent Job Title *")),
    ("current_ctc", ("Current Annual Salary *", "What is your current annual CTC in INR ? *", "What is your current Compensation (Fixed) ? *")),
    ("expected_ctc", ("What is your expected annual CTC (lakhs/yr) *", "What are your compensation expectations? *", "What is your desired base salary expectation?")),
    ("notice_period", ("Official Notice Period *", "How soon you can join us? *", "What is your earliest available start date? *")),
    ("experience_years", ("Total Professional Experience *", "How many years of experience do you have in overall? *")),
    ("how_heard", ("How did you first hear about Acme? *", "How did you come to know about Acme? *")),
    ("needs_sponsorship", ("Will you require our company to sponsor you to obtain, maintain or extend employment/work authorization? *",
                           "Do you, now or in the future, require a work permit, visa, or additional right to work support? *")),
    ("work_authorized", ("Are you legally eligible/authorized to work in the country that you are applying? *", "Do you have the legal right to work in India?")),
    ("willing_to_relocate", ("Would you be willing to relocate to Delhi NCR, should the role require it? *",)),
    # What was answered wrongly, or could have been: they aren't questions for a detail of yours.
    (None, ("Personal statement", "Statement of purpose", "State your reasons for applying", "Address Line 2", "PIN", "Post applied for", "Preferred programming language",
            "Languages known", "Region", "Estate", "IP address", "Phone Device Type *", "Country Phone Code", "Location Preference *", "Variable Salary *",
            "If yes, please provide your Acme employment details: job title, dates and the country you worked in",
            'If "Employee Referral" was selected for "How did you hear about this job?" please type the full name of the referrer.',
            "Do you have a non-compete agreement with your current employer? *", "May we contact your current employer?", "Do you have overall 8 years of experience? *",
            "Have you interviewed with Acme or any of its portfolio companies? *", "Have you added your full legal name and surname? *",
            "What is the second highest academic qualification you have received? *", "What is your current CTC and expected CTC, in Lakhs Per Annum? *",
            "Would you need to relocate to work regularly from one of these offices? *", "Do you need relocation assistance?",
            "Mention your highest qualification and year of passing (Bachelors, Masters, etc) *", "Highest Diploma/qualification achieved *", "Current Variable Compensation *",
            "What is your current compensation (Base, Bonus, RSU) and What is your Notice Period? *", "Please select the country or countries you anticipate working in for the role *",
            "Do you meet the work authorization and location requirements for the role (as posted)? *",
            "Describe your current role *", "Why do you want to leave your current company?", "How long have you been in your current position?", "Reason for leaving your current job title")),
])
def test_what_a_label_asks_for(key, labels):
    assert {label: classify(label) for label in labels} == dict.fromkeys(labels, key)


@pytest.mark.parametrize(("label", "at_home", "says"), [
    ("Are you legally authorized to work in India? *", True, "Yes"), ("Are you legally authorized to work in India? *", False, "Yes"),
    ("Are you legally authorized to work in the country where this role is located? *", True, "Yes"),
    ("Are you legally authorized to work in the country where this role is located? *", False, None),  # in Berlin, or nobody knows where
    ("Are you legally authorized to work in the United States? *", True, None), ("Are you authorized to work in the US? *", True, None),
    ("Will you now or in the future require sponsorship to work in the UK? *", True, None),
    ("Will you now or in the future require sponsorship for employment visa status? *", True, "No"),
    ("Will you now or in the future require sponsorship for employment visa status? *", False, None)])
def test_where_you_may_work_is_said_of_india_only(label, at_home, says):
    """A legal question: on 29 Dec 2026 the helper would have said that Kush may work in the United States."""
    field = F(0, 0, "select", "select", label=label, options=["Yes", "No"], required=True)
    plan = plan_fill([field], PROFILE, [], None, None, at_home)
    assert [a.value for a in plan.actions] == ([says] if says else []) and plan.needs_input == ([] if says else [label])


@pytest.mark.parametrize(("label", "details", "says"), [
    ("Are you legally authorized to work in India without sponsorship? *", {}, "Yes"),
    ("Do you have the right to work in India without the need for visa sponsorship? *", {}, "Yes"),
    ("Are you legally authorized to work in India without sponsorship? *", {"needs_sponsorship": True}, None),
    ("Are you legally authorized to work in India without sponsorship? *", {"needs_sponsorship": None}, None),
    ("Are you authorized to work in India, and will you ever need sponsorship? *", {}, None),  # which of the two does a Yes answer?
    ("Will you need sponsorship to be authorized to work in India? *", {}, "No"),
    ("Do you have any restrictions on your right to work in India? *", {}, None)])
def test_a_question_about_both_is_answered_only_when_one_answer_is_true_of_both(label, details, says):
    field = F(0, 0, "select", "select", label=label, options=["Yes", "No"], required=True)
    plan = plan_fill([field], {**PROFILE, **details}, [], None, None, at_home=True)
    assert [a.value for a in plan.actions] == ([says] if says else [])


def test_boxes_to_tick_say_what_is_true_and_only_that():
    def ticked(label, *options, **details):
        boxes = [F(0, i, "input", "checkbox", label=label, option_label=o, name=f"b{i}", required=True) for i, o in enumerate(options or [label])]
        plan = plan_fill(boxes, {**PROFILE, **details}, [], None, None, at_home=True)
        return [boxes[a.idx].option_label for a in plan.actions], plan.needs_input

    india, states = "I am authorized to work in India *", "I am authorized to work in the United States *"
    assert ticked(india) == ([india], []) and ticked(states) == ([], [states])
    assert ticked(india, work_authorized=False) == ([], [india])
    asked = "Are you authorized to work in India? *"
    assert ticked(asked, "Yes", "No") == (["Yes"], []) and ticked(asked, "Yes", "No", work_authorized=False) == (["No"], [])
    assert ticked(asked, "Yes", "No", work_authorized=None) == ([], [asked])


@pytest.mark.parametrize(("label", "says"), [
    ("What is your current location and are you willing to relocate to Pune? *", None),  # a "Yes" would be half of it
    ("The role needs to be based in Pune. Are you based in Pune or open to relocate there? *", "Yes"),
    ("Please enter your current city, state (or province), and country. *", "Noida, Uttar Pradesh, India"), ("Where do you live? (city and state) *", "Noida, Uttar Pradesh"),
    ("Home Address (Street, City, State, Zip) *", "12 Example Road, Noida, Uttar Pradesh, 201301, India"), ("Current Address (Street Address)? *", "12 Example Road"),
    ("Where do you live? *", "Noida"), ("Country of residence *", "India"), ("What is your current CTC and your notice period? *", None), ("Notice period *", "Immediate")])
def test_what_you_type_answers_the_whole_question(label, says):
    details = {**KNOWN, "willing_to_relocate": True, "current_ctc": "0", "notice_period": "Immediate"}
    plan = plan_fill([F(0, 0, "input", "text", label=label, required=True)], details, [], None, None)
    assert [a.value for a in plan.actions] == ([says] if says else []) and plan.needs_input == ([] if says else [label])


def test_a_city_is_picked_by_its_name_and_never_becomes_a_country():
    towns = ["Greater Noida, Uttar Pradesh, India", "Noida, Uttar Pradesh, India", "Noida, Haryana, India", "India"]

    def picked(label, options, **details):
        plan = plan_fill([F(0, 0, "select", "select", label=label, options=options, required=True)], {**KNOWN, **details}, [], None, None)
        return plan.actions[0].value if plan.actions else None

    assert picked("City *", towns) == "Noida, Uttar Pradesh, India" and picked("Location (City) *", towns, state="") is None
    assert picked("City *", ["Greater Noida", "Delhi", "India"]) is None and picked("Current Location *", ["Delhi", "Noida"]) == "Noida"
    assert picked("City *", ["Delhi", "Mumbai"], city="New Delhi") == "Delhi"
    assert picked("Where are you currently located? *", ["Nepal", "India"]) == "India" and picked("Location *", ["Pune, India", "Remote, India"]) is None


def test_a_detail_goes_only_where_its_the_whole_answer():
    def typed(label, **more):
        return planned([F(0, 0, "input", "text", label=label, required=True)], {**KNOWN, "experience_years": "2", "current_company": "Acme", **more})[0].get(label)

    assert typed("Total years of experience *") == "2" and typed("How many years of experience you have in Java development? *") is None
    assert typed("How many years of experience you have in Java development? *", experience_years="0") == "0"  # none at all is none with Java
    assert typed("Work authorization status *") is None and typed("Are you authorized to work in India? *") == "Yes"
    long = "Please tell us in some detail about the projects at your current company that you're proud of, and what your own part in each of them was *"
    assert typed(long) is None
    where = F(0, 0, "select", "select", label="Where are you currently located? *", options=["Afghanistan", "Albania", "India"], required=True)
    assert planned([where])[0] == {where.label: "India"}


def test_plan_never_touches_sensitive_fields_or_existing_values():
    fields = [F(0, 0, "input", "text", label="Gender identity"), F(0, 1, "input", "text", label="Phone", value="already there"),
              F(0, 2, "input", "checkbox", label="I agree to the terms", required=True)]
    plan = plan_fill(fields, PROFILE, ANSWERS, None, None)
    assert plan.actions == [] and plan.sensitive == ["Gender identity"] and plan.needs_input == ["I agree to the terms"]


KNOWN = {**PROFILE, "street": "12 Example Road", "city": "Noida", "state": "Uttar Pradesh", "postal_code": "201301", "citizenship": "India", "gender": "Male",
         "birth_date": "2005-03-04", "current_title": "Student"}


def planned(fields, profile=KNOWN, answers=()):
    """What goes into each field, by its label; what's left to you; and what's left alone."""
    plan = plan_fill(fields, profile, list(answers), "cv.pdf", None)
    return {a.label: a.value for a in plan.actions}, plan.needs_input, plan.sensitive


def test_what_a_form_asks_about_you_as_a_person_is_filled_only_where_it_insists():
    def asks(required):
        return [F(0, 0, "select", "select", label="Gender", options=["Select", "Female", "Male"], required=required),
                F(0, 1, "input", "date", label="Date of birth", required=required),
                F(0, 2, "input", "text", label="Marital status", required=required), F(0, 3, "input", "text", label="Aadhaar number", required=required)]

    single = [{"question": "Marital status", "answer": "Single"}]
    assert planned(asks(False), answers=single) == ({}, [], ["Gender", "Date of birth", "Marital status", "Aadhaar number"])
    assert planned(asks(True), answers=single) == ({"Gender": "Male", "Date of birth": "2005-03-04", "Marital status": "Single"}, ["Aadhaar number"], [])
    # Nothing is guessed: not from another question, and not when you've left it empty.
    assert planned(asks(True), PROFILE, [{"question": "Is your marital status relevant?", "answer": "No"}]) == (
        {}, ["Gender", "Date of birth", "Marital status", "Aadhaar number"], [])


@pytest.mark.parametrize(("kind", "label", "hint", "goes_in"), [
    ("date", "Date of birth *", "", "2005-03-04"), ("text", "Date of birth *", "DD/MM/YYYY", "04/03/2005"), ("text", "Date of birth *", "mm-dd-yyyy", "03-04-2005"),
    ("text", "Date of birth (yyyy/mm/dd) *", "", "2005/03/04"), ("text", "Date of birth *", "", None), ("text", "Date of birth *", "mm/dd/mm", None)])
def test_a_date_goes_in_the_way_the_box_takes_it(kind, label, hint, goes_in):
    filled, needs, _ = planned([F(0, 0, "input", kind, label=label, hint=hint, required=True)])
    assert filled == ({label: goes_in} if goes_in else {}) and needs == ([] if goes_in else [label])


def test_an_address_goes_in_parts_or_whole_as_the_form_has_it():
    parts = [F(0, i, "input", "text", label=label) for i, label in enumerate(("Address *", "City", "State", "PIN code", "Country"))]
    assert planned(parts)[0] == {"Address *": "12 Example Road", "City": "Noida", "State": "Uttar Pradesh", "PIN code": "201301", "Country": "India"}
    assert planned([F(0, 0, "textarea", "textarea", label="Permanent address")])[0] == {"Permanent address": "12 Example Road, Noida, Uttar Pradesh, 201301, India"}
    assert planned([F(0, 0, "input", "text", label="Address Line 1")])[0] == {"Address Line 1": "12 Example Road"}


def test_a_job_on_your_cv_is_not_begun_with_a_title_alone_nor_given_your_address():
    line = ("Job Title", "Company", "State", "Country", "Description", "Start Date", "End Date")
    rows = [F(0, i, "input", "text", label=label) for i, label in enumerate((*line, "Email", "State"))]
    assert planned(rows)[0] == {"Email": "kush@example.com", "State": "Uttar Pradesh"} and planned(rows)[1] == []
    both = planned(rows, {**KNOWN, "current_company": "Acme"})[0]
    assert (both["Job Title"], both["Company"]) == ("Student", "Acme")
    plain = [F(0, i, "input", "text", label=label) for i, label in enumerate(("Company", "Job title", "City"))]  # no dates: it's about you
    assert planned(plain)[0] == {"Job title": "Student", "City": "Noida"}


def test_a_saved_answer_goes_into_lists_and_choices_when_it_is_the_same_question():
    def choice(label, *options, required=True):
        return [F(0, i, "input", "radio", label=label, group="g", option_label=o, required=required) for i, o in enumerate(options)]

    visible = [{"question": "Visibility as candidate", "answer": "Only for the job I applied to"}]
    assert planned(choice("Visibility as candidate *", "For all recruiters", "Only for the job I applied to"), answers=visible)[0] == {
        "Visibility as candidate *": "Only for the job I applied to"}
    device = F(0, 0, "select", "select", label="Phone Device Type *", options=["Select One", "Home", "Mobile"], required=True)
    assert planned([device], {}, [{"question": "Phone device type", "answer": "Mobile"}])[0] == {"Phone Device Type *": "Mobile"}
    # A long answer with a "no" in it doesn't say No, and another question's answer isn't this one's.
    projects = [{"question": "Projects", "answer": "There is no better proof than Python code that runs"}]
    assert planned(choice("Do you have any projects? *", "Yes", "No"), answers=projects) == ({}, ["Do you have any projects? *"], [])
    shifts = [{"question": "Are you willing to work night shifts in Pune?", "answer": "Yes"}]
    assert planned(choice("Are you willing to work night shifts in Berlin on weekends? *", "Yes", "No"), answers=shifts)[0] == {}
    # Your details come first; a saved answer helps out where no option says what they do.
    degree = F(0, 0, "select", "select", label="Degree *", options=["Select", "Bachelor's", "Master's"], required=True)
    assert planned([degree], {"degree": "B.E. Computer Science"}, [{"question": "Degree", "answer": "Bachelor's"}])[0] == {"Degree *": "Bachelor's"}


def test_the_language_for_letters_is_english_where_a_list_offers_it():
    asked = "Please choose your notification language *"
    options = ["Select an option", "Czech", "Dutch", "English"]
    assert planned([F(0, 0, "select", "select", label=asked, options=options, required=True)], {})[0] == {asked: "English"}
    assert planned([F(0, 0, "select", "select", label=asked, options=options[:3], required=True)], {}) == ({}, [asked], [])
    assert planned([F(0, 0, "input", "text", label="Preferred language *", required=True)], {}) == ({}, ["Preferred language *"], [])  # C++, perhaps


def test_a_password_is_never_filled_in_whatever_it_is_called():
    boxes = [F(0, i, "input", "password", label=label) for i, label in enumerate(("Password", "Email password", "Phone"))]
    plan = plan_fill([*boxes, F(0, 9, "input", "password", label="Repeat it", value="set")], PROFILE, [{"question": "Password", "answer": "no"}], None, None)
    assert plan.actions == [] and plan.needs_input == ["Password", "Email password", "Phone"]


def test_a_box_that_says_so_is_left_empty():
    boxes = [F(0, i, "input", "text", label=label, required=True) for i, label in enumerate((
        "Enter website. This input is for robots only, do not enter if you're human.", "Leave this field blank (phone)", "Please keep the box empty: email",
        "Phone: if you are human, leave this field blank"))]
    plan = plan_fill(boxes, {**PROFILE, "portfolio_url": "https://kush.example.com"}, [], None, None)
    assert plan.actions == [] and plan.needs_input == []
    ordinary = [F(0, i, "input", "text", label=label) for i, label in enumerate(("LinkedIn URL (leave blank if you don't have one)", "Phone (if none, leave blank)"))]
    assert [a.key for a in plan_fill(ordinary, PROFILE, [], None, None).actions] == ["linkedin_url", "phone"]


def test_the_location_in_a_line_of_your_cv_is_not_where_you_live():
    def filled(*labels):
        plan = plan_fill([F(0, i, "input", "text", label=label) for i, label in enumerate(labels)], {**PROFILE, "city": "Noida", "college": "BITS"}, [], None, None)
        return [labels[a.idx] for a in plan.actions]

    assert filled("Email", "Location", "City") == ["Email", "Location", "City"]
    assert filled("Job Title", "Company", "Description", "Location", "Start date", "School", "Major", "Location", "Phone", "Location") == ["School", "Phone", "Location"]
    assert filled("Current company", "Location") == ["Location"]  # that's asked of you


def test_an_option_is_matched_by_whole_words():
    assert pick_option(["Select", "Yes", "No"], "Technology Intern", "current_title") is None
    # Until 29 Dec 2026, none at all became "10 - 15" years, because of the 0 in it.
    assert pick_option(["1", "2", "10 - 15"], "0", "experience_years") is None and pick_option(["0-2 years", "2-4 years"], "0", "experience_years") == "0-2 years"
    assert pick_option(["Bachelors Degree", "Masters Degree"], "Bachelor", "degree") == "Bachelors Degree"
    assert pick_option(["Computer Science", "Economics"], "B.E. Computer Science", "major") == "Computer Science"
    assert pick_option(["British Indian Ocean Territory (IOT)", "India (IND)"], "India", "country") == "India (IND)"
    assert pick_option(["American", "Indian"], "India", "citizenship") == "Indian"
    assert pick_option(["Female (F)", "Male (M)"], "Male", "gender") == "Male (M)" and pick_option(["Woman", "Man"], "Male", "gender") == "Man"
    assert pick_option(["Female", "Other"], "Male", "gender") is None
    # More than one that could be meant is none.
    assert pick_option(["No", "Yes, by a current employee", "Yes, by a former employee"], "Yes", "answer") is None
    assert pick_option(["Yes, as a citizen", "Yes, with a visa", "No"], "Yes", "work_authorized") is None
    assert pick_option(["Science", "Computer Science"], "B.E. Computer Science", "major") == "Computer Science"


def test_your_marks_at_school_are_never_mixed_up():
    """Until 29 Dec 2026 a box for the 12th class's percentage got the CGPA, or the marks of the 10th: the digits weren't looked at."""
    marks = [{"question": "Class XII (12th) percentage / marks", "answer": "91"}, {"question": "Class X (10th) percentage / marks", "answer": "82"}]

    def goes_in(label):
        return planned([F(0, 0, "input", "text", label=label, required=True)], {**KNOWN, "cgpa": "8.1", "graduation_year": "2027", "college": "Example University"}, marks)[0].get(label)

    assert {goes_in(q) for q in ("12th Percentage *", "12th marks (%)", "XII Percentage", "HSC percentage *", "Class 12 marks", "Higher Secondary marks *", "Intermediate Percentage")} == {"91"}
    assert {goes_in(q) for q in ("10th Percentage *", "Class X marks", "SSC Percentage *", "10th marks (%)")} == {"82"}
    assert {goes_in(q) for q in ("12th passing year *", "Class 12 school name", "10th board", "HSC college", "Percentage *", "10th and 12th percentage", "Diploma percentage")} == {None}
    assert (goes_in("CGPA / Percentage *"), goes_in("Year of passing *"), goes_in("College *")) == ("8.1", "2027", "Example University")


def test_yes_no_only_when_profile_says_so():
    fields = [F(0, 0, "select", "select", label="Willing to relocate?", options=["Yes", "No"], required=True)]
    assert plan_fill(fields, PROFILE, [], None, None).needs_input == ["Willing to relocate?"]
    plan = plan_fill(fields, {**PROFILE, "willing_to_relocate": False}, [], None, None)
    assert [(a.op, a.value) for a in plan.actions] == [("select", "No")]


def test_answer_bank_matching():
    assert match_answer("Why do you want to work here? *", ANSWERS) == ANSWERS[0]
    assert match_answer("Describe a conflict with a teammate", ANSWERS) is None
    assert match_answer("Why do you want to work here? Please answer in at most 200 words, and be specific *", ANSWERS) == ANSWERS[0]


def test_a_saved_word_in_a_long_question_isnt_that_question():
    """Kush's "Projects" would have gone into a question about API testing: it stands somewhere in it (found on 29 Dec 2026, on real forms)."""
    projects = [{"question": "Projects", "answer": "My job board."}, {"question": "Certifications", "answer": "Deep Learning"}]
    for label in ("Projects (if any) *", "Relevant projects", "Please describe your projects *"):
        assert match_answer(label, projects) == projects[0], label
    for label in ("Do you have hands-on experience with API testing? Please briefly describe your experience, including relevant projects or use cases. *", "How many projects have you led? *",
                  "Do you have any certifications in AWS? *", "Subprojects"):
        assert match_answer(label, projects) is None, label


def test_blocked_hosts():
    assert blocked_host("www.linkedin.com") and blocked_host("naukri.com") and not blocked_host("boards.greenhouse.io")


# ------------------------------------------------------------------ endpoint
def test_autofill_endpoint_builds_payload(client, popen, monkeypatch):
    app.dependency_overrides[get_llm] = lambda: FakeLLM()
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)
    client.put("/api/settings/profile", json={"first_name": "Kush", "phone": "+91 1", "work_authorized": True, "about": "For the AI"}, headers=h)
    r = client.post("/api/resumes", json={"name": "base", "content": "x"}, headers=h).json()
    client.post(f"/api/resumes/{r['id']}/pdf", files={"file": ("cv.pdf", b"%PDF-1.4 test", "application/pdf")}, headers=h)
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1",
                                               "resume_version_id": r["id"]}, headers=h).json()
    client.post(f"/api/applications/{a['id']}/answer", json={"question": "Why Acme?"}, headers=h)
    res = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h)
    assert res.status_code == 200, res.text
    assert res.json()["started"] and res.json()["warnings"] == []
    args, kw = popen[0]
    assert args[1:3] == ["-m", "app.autofill"] and kw["cwd"].endswith("backend")
    payload = json.loads(Path(args[3]).read_text())
    assert payload["url"].startswith("https://boards.greenhouse.io") and payload["profile"]["phone"] == "+91 1"
    assert (payload["company"], payload["role"], payload["at_home"]) == ("Acme", "SWE", False)  # whose site to trust, which job, and is it in India
    assert "For the AI" not in json.dumps(payload)
    assert Path(payload["resume_pdf"]).name == "Resume.pdf" and Path(payload["resume_pdf"]).read_bytes() == b"%PDF-1.4 test"
    assert {"question": "Why Acme?", "answer": "Because", "by_ai": True, "only_there": False} in payload["answers"]
    assert payload["channel"] == ("msedge" if sys.platform == "win32" else None)
    assert client.get(f"/api/applications/{a['id']}/autofill", headers=h).json()["state"] == "none"
    Path(payload["result_path"]).write_text(json.dumps({**runner.new_result(payload["url"]), "state": "filled", "filled": 7}))
    going = client.get(f"/api/applications/{a['id']}/autofill", headers=h).json()
    assert (going["state"], going["filled"], going["posting_url"]) == ("filled", 7, None)


def test_your_newest_resume_goes_along_when_none_is_chosen(client, db, popen, monkeypatch):
    """A job added from Discover has no resume, and Siemens' form was left without one on 29 Dec 2026, with two of them on file."""
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)

    def version(name, pdf=True, **more):
        r = ResumeVersion(user_id=1, name=name, **more)
        db.add(r)
        db.commit()
        if pdf:
            client.post(f"/api/resumes/{r.id}/pdf", files={"file": ("cv.pdf", b"%PDF-1.4 " + name.encode(), "application/pdf")}, headers=h)
        return r.id

    def went_along(app_id):
        said = client.post(f"/api/applications/{app_id}/autofill", json={}, headers=h).json()
        sent = json.loads(Path(popen[-1][0][3]).read_text())["resume_pdf"]
        return (Path(sent).read_bytes().decode()[9:] if sent else None), said, client.get(f"/api/applications/{app_id}", headers=h).json()["resume_name"]

    job = {"company": "Acme", "role": "SWE", "job_url": "https://boards.greenhouse.io/acme/jobs/1"}
    one, two = (client.post("/api/applications", json=job, headers=h).json()["id"] for _ in range(2))
    text, said, kept = went_along(one)
    assert (text, kept) == (None, None) and "There's no resume to attach" in said["warnings"][0]
    old = version("November")
    newest = version("December")
    version("For another job", parent_id=newest, application_id=two)
    version("Only a link", pdf=False)
    text, said, kept = went_along(one)
    assert (text, kept) == ("December", "December") and said["message"].endswith("It attaches December.") and "resume" not in " ".join(said["warnings"])
    client.patch(f"/api/applications/{two}", json={"resume_version_id": old, "location": "Bengaluru, India"}, headers=h)
    assert went_along(two)[0] == "November"  # the one you chose
    assert json.loads(Path(popen[-1][0][3]).read_text())["at_home"] is True


@pytest.mark.parametrize(("url", "twin", "opens", "says"), [
    ("https://boards.greenhouse.io/acme/jobs/1", None, "https://boards.greenhouse.io/acme/jobs/1", "from the job's page to the application form"),
    ("https://jobsforfreshers.example/acme/", None, "https://jobsforfreshers.example/acme/", "goes on from there to Acme's own page"),
    ("https://www.shine.com/jobs/1", None, "https://www.shine.com/jobs/1", "press Apply there yourself"),
    # A check has found the company's own page since: it starts there, also when the link was one it never opens.
    ("https://in.linkedin.com/jobs/view/1", "https://careers.acme.com/job/12345", "https://careers.acme.com/job/12345", "application form"),
])
def test_where_it_starts_and_what_it_says(client, db, popen, monkeypatch, url, twin, opens, says):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": url}, headers=h).json()
    if twin:
        db.add(JobPosting(user_id=1, source="alert:linkedin", url=url, twin_url=twin, twin_source="page", title="SWE", company="Acme", dedupe_key="x",
                          status="added", application_id=a["id"], fetched_at=utcnow()))
        db.commit()
    started = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h).json()
    assert says in started["message"] and json.loads(Path(popen[0][0][3]).read_text())["url"] == opens
    yours = "https://apply.example/the-link-you-put-there"
    client.patch(f"/api/applications/{a['id']}", json={"job_url": yours}, headers=h)
    client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h)
    assert json.loads(Path(popen[1][0][3]).read_text())["url"] == yours


GOOGLE_FORM = "https://docs.google.com/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/viewform"
BLOG = "https://jobsforfreshers.example/acme/"


# yours: whose page the link opens is known. unproven: the job in Discover, and the application, warn of the form.
@pytest.mark.parametrize(("source", "url", "twin", "job_url", "company", "yours", "unproven"), [
    ("serpapi", BLOG, GOOGLE_FORM, GOOGLE_FORM, "Acme", False, True),  # added from Discover, once a check had read the blog
    ("serpapi", BLOG, GOOGLE_FORM, BLOG, "Acme", False, True),  # added before that
    ("manual", BLOG, GOOGLE_FORM, GOOGLE_FORM, "Acme", False, True),  # you imported the blog's page: the form on it you've never seen
    ("manual", BLOG, GOOGLE_FORM, BLOG, "Acme", False, True),
    ("alert:email", GOOGLE_FORM + "?utm_source=mail", None, GOOGLE_FORM, "Acme", False, True),
    ("serpapi", BLOG, GOOGLE_FORM, GOOGLE_FORM, "Google", False, True),  # docs.google.com is no proof for Google either
    ("serpapi", BLOG, "https://sites.google.com/view/hiring-2027/apply", "https://sites.google.com/view/hiring-2027/apply", "Google", False, True),
    ("manual", GOOGLE_FORM, None, GOOGLE_FORM, "Acme", True, False),  # you imported it
    ("greenhouse:acme", GOOGLE_FORM, None, GOOGLE_FORM, "Acme", True, False),  # the company's own list has it
    ("alert:email", "https://app.joinsuperset.com/students/jobprofiles/1", None, "https://app.joinsuperset.com/students/jobprofiles/1", "Acme", False, False),
    ("serpapi", BLOG, "https://careers.acme.com/job/12345", "https://careers.acme.com/job/12345", "Acme", False, False),
    (None, None, None, GOOGLE_FORM, "Acme", True, False),  # an application you wrote yourself
    (None, None, None, "https://freshershunt.in/acme-2027/", "Acme", False, False),  # a form on a blog's own page isn't the company's
])
def test_which_forms_need_your_word_that_theyre_the_companys(client, db, popen, monkeypatch, source, url, twin, job_url, company, yours, unproven):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    h = register(client)
    a = client.post("/api/applications", json={"company": company, "role": "SWE", "job_url": job_url}, headers=h).json()
    if source:
        db.add(JobPosting(user_id=1, source=source, url=url, twin_url=twin, twin_source=twin and "page", title="SWE", company=company, dedupe_key="x",
                          status="added", application_id=a["id"], fetched_at=utcnow()))
        db.commit()
        assert client.get("/api/jobs?status=added", headers=h).json()["items"][0]["unproven_form"] is unproven
    assert client.get(f"/api/applications/{a['id']}", headers=h).json()["unproven_form"] is unproven
    assert client.patch(f"/api/applications/{a['id']}", json={"notes": "x"}, headers=h).json()["unproven_form"] is unproven
    said = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=h).json()["message"]
    assert ("Anybody can make such a form" in said) is unproven and json.loads(Path(popen[0][0][3]).read_text())["yours"] is yours
    # A link that you put there since is one you gave.
    assert client.patch(f"/api/applications/{a['id']}", json={"job_url": "https://forms.gle/another"}, headers=h).json()["unproven_form"] is False


def test_you_say_that_a_form_is_theirs_and_only_when_asked(client, db, popen, monkeypatch, settings):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    owner, friend = register(client), register(client, "f@example.com")
    a = client.post("/api/applications", json={"company": "Acme", "role": "SWE", "job_url": GOOGLE_FORM}, headers=owner).json()
    at = f"/api/applications/{a['id']}/autofill"
    assert client.post(f"{at}/go-on", headers=owner).status_code == 422  # nothing is open
    client.post(at, json={}, headers=owner)
    payload = json.loads(Path(popen[0][0][3]).read_text())
    asking = {**runner.new_result(GOOGLE_FORM), "state": "waiting", "note": "Is this form really Acme's?", "asks": True}
    Path(payload["result_path"]).write_text(json.dumps(asking))
    assert client.get(at, headers=owner).json()["asks"] is True
    assert client.post(f"{at}/go-on", headers=friend).status_code == 403 and not Path(payload["yes_path"]).exists()
    going = client.post(f"{at}/go-on", headers=owner).json()
    assert (going["asks"], going["state"], going["note"]) == (False, "looking", "") and Path(payload["yes_path"]).exists()
    assert client.get(at, headers=owner).json()["asks"] is False  # until the window has looked again
    client.post(at, json={}, headers=owner)
    assert not Path(payload["yes_path"]).exists()  # the next run asks again
    client.post(at, json={}, headers=owner)
    Path(payload["result_path"]).write_text(json.dumps({**asking, "state": "ended"}))  # you closed the window right after your answer
    Path(payload["yes_path"]).touch()
    assert client.post(f"{at}/go-on", headers=owner).status_code == 422 and client.get(at, headers=owner).json()["state"] == "ended"
    settings(autofill_enabled=False)
    assert client.post(f"{at}/go-on", headers=owner).status_code == 403


def test_autofill_guards(client, popen, monkeypatch, settings):
    monkeypatch.setattr("app.browser.installed", lambda: True)
    owner = register(client)
    friend = register(client, "friend@example.com")
    a = client.post("/api/applications", json={"company": "X", "role": "Y"}, headers=owner).json()
    assert client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=owner).status_code == 422  # no link
    client.patch(f"/api/applications/{a['id']}", json={"job_url": "https://www.linkedin.com/jobs/view/123"}, headers=owner)
    r = client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=owner)
    assert r.status_code == 422 and "LinkedIn" in r.json()["detail"]
    b = client.post("/api/applications", json={"company": "X", "role": "Y", "job_url": "https://jobs.lever.co/x/1"}, headers=friend).json()
    assert client.post(f"/api/applications/{b['id']}/autofill", json={}, headers=friend).status_code == 403  # not the owner
    settings(autofill_enabled=False)
    assert client.post(f"/api/applications/{a['id']}/autofill", json={}, headers=owner).status_code == 403
    assert popen == []


# ------------------------------------------------------------------ real browser (opt-in: JT_TEST_BROWSER=/path/to/chrome)
BROWSER = os.environ.get("JT_TEST_BROWSER")


@pytest.fixture()
def form_server():
    root = Path(__file__).parent / "fixtures" / "forms"
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=str(root)))
    server.RequestHandlerClass.log_message = lambda *a, **k: None
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_browser_fills_form_and_never_submits(form_server, tmp_path):
    from playwright.sync_api import sync_playwright


    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{form_server}/apply.html")
        plan = plan_fill(fields_of(page), PROFILE, ANSWERS, str(pdf), None, at_home=True)
        _, failed = hands.carry_out(page, plan)
        got = page.evaluate("""() => ({
            first: first_name.value, last: last_name.value, email: email.value, phone: phone.value, li: li.value,
            auth: auth.value, spon: document.querySelector('input[name=spon]:checked')?.parentElement.textContent.trim(),
            gender: gender.value, why: why.value, ctc: ctc.value, consent: consent.checked, files: resume.files.length,
            submitted: window.__submitted === true })""")
        browser.close()
    assert failed == []
    assert got == {"first": "Kush", "last": "Sharma", "email": "kush@example.com", "phone": "+91 98765 43210",
                   "li": "https://linkedin.com/in/kush", "auth": "Yes", "spon": "No", "gender": "", "why": ANSWERS[0]["answer"],
                   "ctc": "", "consent": False, "files": 1, "submitted": False}
    assert set(plan.needs_input) == {"Expected CTC *", "I agree to the privacy policy"}
    assert plan.sensitive == ["Gender"]


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_multi_step_form_behind_apply_sign_in_and_custom_dropdowns(form_server, tmp_path, monkeypatch):
    """A Workday-shaped site: the Apply button appears late, then "Apply Manually", a sign-in step, and a form in
    steps whose dropdowns are buttons and type-to-search boxes. The test signs in and moves to the next step itself,
    as you would; the helper fills each step as it appears and never signs in, moves on or submits."""
    from playwright.sync_api import sync_playwright


    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    monkeypatch.setattr(job_pages, "PLATFORMS", ("127.0.0.1",))  # the test server is the hiring platform here
    payload = {"url": f"{form_server}/workday.html", "company": "Fiserv", "role": "Technology Analyst Trainee",
               "profile": {**PROFILE, "how_heard": "LinkedIn"}, "answers": ANSWERS, "resume_pdf": str(pdf), "cover_letter": None, "at_home": True}
    result = runner.new_result(payload["url"])
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, headless=True, args=["--no-sandbox"])
        ctx = browser.new_context()
        page, helper = ctx.new_page(), runner.Helper(payload, result, lambda: None)
        helper.start(page)
        helper.settle(ctx)  # waits for Apply, then Apply Manually
        assert page.input_value("#user") == "" and result["filled"] == 0  # sign-in pages are yours
        assert result["state"] == "waiting" and "Sign in" in result["note"]

        page.click("#signin")  # you sign in
        helper.settle(ctx)
        step1 = page.evaluate("() => ({first: first.value, last: last.value, country: country.textContent, "
                              "phone: document.getElementById('phone')?.value})")
        assert step1 == {"first": "Kush", "last": "Sharma", "country": "India", "phone": "+91 98765 43210"}  # phone appeared after the country
        page.fill("#phone", "")  # you clear a field: it stays cleared
        helper.settle(ctx)
        assert page.input_value("#phone") == ""

        page.click("#next")  # you click Save and Continue
        helper.settle(ctx)
        step2 = page.evaluate("() => ({spon: spon.textContent, heard: document.getElementById('heard-value').value, "
                              "files: cv.files.length, steps: window.__steps, submitted: window.__submitted})")
        browser.close()
    assert step2 == {"spon": "No", "heard": "LinkedIn", "files": 1, "steps": 1, "submitted": False}
    assert result["filled"] == 7 and result["ok"]


def test_planner_chooses_from_custom_dropdowns_and_skips_unpicked_placeholders():
    fields = [F(0, 0, "listbox", "listbox", label="Country *"), F(0, 1, "input", "combobox", label="How did you hear about us?"),
              F(0, 2, "listbox", "listbox", label="Gender")]
    plan = plan_fill(fields, {**PROFILE, "how_heard": "Referral"}, [], None, None)
    assert [(a.op, a.value) for a in plan.actions] == [("choose", "India"), ("choose", "Referral")]
    assert plan.sensitive == ["Gender"]


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_runner_end_to_end_writes_result(form_server, tmp_path, monkeypatch):
    monkeypatch.setattr(job_pages, "PLATFORMS", ("127.0.0.1",))
    payload = {"url": f"{form_server}/job.html", "company": "Acme", "role": "Software Engineer", "profile": PROFILE, "answers": ANSWERS,
               "resume_pdf": None, "cover_letter": None,
               "result_path": str(tmp_path / "result.json"), "profile_dir": str(tmp_path / "profile"), "headless": True,
               "executable_path": BROWSER, "browser_args": ["--no-sandbox"]}
    result = run(payload, wait_for_close=False)
    assert result["ok"] and result["filled"] >= 6 and "Resume/CV *" in result["needs_input"]
    assert result["url"].endswith("/apply.html")  # it followed the "Apply now" link, not the search form
    assert json.loads((tmp_path / "result.json").read_text()) == result and result["state"] == "ended"
    blocked = run({**payload, "url": "https://www.linkedin.com/jobs/view/1"}, wait_for_close=False)
    assert not blocked["ok"] and "doesn't allow" in blocked["error"]


@pytest.mark.skipif(not BROWSER, reason="set JT_TEST_BROWSER to a Chrome/Edge executable to run browser tests")
def test_search_box_inside_a_form_is_opened_without_submitting_it(form_server):
    """A real Enter in a text box submits its form. The helper's Enter reaches the page's search box as a script
    event, which lists the matches but never submits."""
    from playwright.sync_api import sync_playwright


    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=BROWSER, headless=True, args=["--no-sandbox"])
        page = browser.new_page()
        page.goto(f"{form_server}/search.html")
        hands.choose(page.main_frame, page.locator("#heard"), [("LinkedIn", "how_heard")])
        got = page.evaluate("() => ({heard: document.getElementById('heard-value').value, submitted: window.__submitted})")
        with pytest.raises(hands.WouldSubmit):  # its dropdown is a submit button: not clicked, left for you
            hands.choose(page.main_frame, page.locator("#country"), [("India", "country")])
        still = page.evaluate("() => window.__submitted")
        browser.close()
    assert got == {"heard": "LinkedIn", "submitted": False} and still is False


def test_typed_text_never_carries_a_line_break():
    typed = []

    class Keyboard:
        def type(self, text, delay=0):
            typed.append(text)

    class Page:
        keyboard = Keyboard()

    hands.type_text(Page(), "Line one\r\nLine two\n")
    assert typed == ["Line one Line two "]
