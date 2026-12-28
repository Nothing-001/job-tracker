---
paths:
  - "backend/app/autofill/**"
  - "backend/app/{job_pages,blocked_sites}.py"
  - "backend/app/services/originals.py"
  - "backend/tests/{made_up_web,test_apply,test_drafts,test_job_pages,test_new_account,test_reach_the_form}.py"
---

# From a job's link to its form

What was measured, and what each site's terms say, is in `docs/project-log.md` (28 Dec 2026).

- **Whose page it is decides everything** (`job_pages.py`): `takes_applications` is true for the company's own site, by the name
  somebody had to register, and for the hiring platforms in `PLATFORMS`. Only there does the helper press buttons and fill a form in
  steps. On any other page it opens links, points at buttons, and takes only a form that asks for name, contact and resume for an
  application. A new platform is one name in that list.
- **It types only where it's known whose page it is** (`runner._whose`, kept for each tab as `sure`, #92): the company's own
  (`_theirs`), what that leads to with the steps after it, and the link Kush gave (`yours` in the payload). It's about the address,
  not the job: a form that a check found on a blog he imported isn't his link (`filters.by_a_listing`), and a blog's own page is
  nobody's proof, whoever gave it (`only_lists`). A sign-in on the way changes nothing, and is asked about first: for a job at
  Google, accounts.google.com and docs.google.com are the company's own site by their name. So ask `anybodys_form` before
  `is_companys`, too (Superset, his placement cell, isn't one). Any other form, he's asked about (`_ask`, `asks` in the result), and
  his yes is a file (`yes_path`) that the app writes and the helper looks for: a button in the page could be pressed by the page. In
  Discover and on the application, `unproven_form` says it in words, because a phone shows no tooltips.
- **Two lists of sites to stay off** (`blocked_sites.py`): `NO_FETCH` is never opened; `HANDS_OFF` is opened for Kush, and nothing is
  read, pressed or filled there. Read a site's terms before the app reads its pages, and put it on the list if they say no. A job
  board in `job_boards.py` must be on one of the two (`test_job_pages.py`). `MAY_READ`, beside them, is for checks (`job-checks.md`).
- **A password doesn't make a page a sign-in** (#94): each form is judged by itself. With a resume to hand in, it's the application, passwords
  and all (Siemens' first step). With your name, or the password asked twice, it makes an account (`forms.sign_up`): it's filled in where
  it's known whose page it is, and the way goes on afterwards (`_join`). It isn't counted in `filled`, because once a part of the
  application is filled in, nothing is pressed any more: a script's "Apply" on its last step would hand it in. One password and no
  name is a sign-in, and stays his. A page tells of a password only whether there's one (`'set'`), and `hands.py` types into no
  password box.
- **What a box says about itself counts:** one "for robots only" is left empty, "Location" in a line of the CV is the employer's or the
  school's, and an option inside the value must be a word of its own ("No" isn't in "Technology").
- **What a question asks for** is decided in `questions.py`, by its label; `planner.py` then takes your detail for it, or else a saved answer.
  A wrong answer is worse than none (#96: whether Kush may work in the United States had been answered with what's true in India, and his
  12th-class percentage with his CGPA). So: a yes-or-no question never gets a name or a company; "If yes, …" is about another answer; whether
  he may work somewhere is answered only when the job is known to be in India (`at_home`) or the question names India, and a question that
  names authorization and then sponsorship asks two things; a city is picked by its own name (Greater Noida isn't Noida), and his state or
  country never stands in for it; the 10th and the 12th class are kept apart; a saved answer goes into a list or a choice only for the same question, and only when one option says it.
  Nothing is matched by a part of it: 0 years had become "10 - 15", and his saved "Projects" went into a long question on API testing that had the word in it
  (#97). A label that asks two things is his. Before you widen a rule, put the wording that it must not match into `test_what_a_label_asks_for`,
  and compare every answer on many real forms before and after: with every detail given, and with his own details and saved answers.
- **What's about him as a person** (gender, date of birth, marital status…) goes only into a form that insists on it. ID numbers, codes a site
  sends, terms and passwords never do (Kush, 29 Dec: "fill everything necessary except the passwords").
- **Lists that a site draws itself** are read before anything is typed into them, because typing hides options (`hands.choose`). Greenhouse
  puts an `aria-hidden` box beside each list, for the browser to insist on: `page.py` skips those.
- **What's still open is answered by the AI** (#97). It began as drafts that he approves one by one. Then he saw a form: "i want you to fill the
  long answers based on what u know about me and my resume". `left_to_you.py` follows the fields that the helper left, from look to look,
  and tells the app the ones that the AI may answer. A thread on the server follows the window until it's closed and asks the AI each
  question once (`services/form_answers.py`): the page can be left, and the window's process knows neither the AI nor the database. An answer goes back as a file
  (`handover.py`) with its question's own words, so a late one can't land in another form, and only into a box that's still empty.
- **Only a long answer goes in by itself** (`form_answers.goes_in_by_itself`): one to a question that he answers in his own words
  (`drafts.is_long`, by what it asks, not by its box), that Claude wrote, and that names nothing which isn't his. A yes or no, a choice, a number and
  the rest wait on the application's page for "Put it in", and only what he put in from there is kept as a `screening_answer`. The window outlines the
  AI's in blue and says to read them. Don't show an answer that waits in the window: the site's scripts could read it.
- **Nobody reads a long answer before it's typed, so what backs it is strict.** Only what he says he did counts (`drafts.what_you_claim`): "Never list
  these as my skills: Docker" had backed "I've used Docker". A part of his facts that says it's not for an answer is given to the AI as just that
  (`for_an_answer`): of it, only what the resume says. The job's description and the question back nothing; a sentence on the job may name what it's
  about, though not as his (`_not_said`). And each is read once more by a request of its own (`_second_look`): one of 40 had begun "I enjoy-proof aside".
- **Most one-line boxes take 255 characters** (Greenhouse), and its form often stands in a frame of the company's page: marks and notes have to work there
  (`hands.Mark` has the frame). Seen on Verista's and Syndigo's forms on 29 Dec.
- **An employer's rule on AI comes first** (`drafts.rule_on_ai`, #97). It's looked for in the labels, in all that the page says and in the job's
  description, before anything is typed (`runner._to_put_in`). Then none of the app's AI goes in: `by_ai` answers (his approved ones, too),
  the letter, a `tailored` resume. The window and the card quote the rule, name what was in before it showed, and say that a resume an AI helped with counts, too:
  the app can't know that, and his December one is such a resume. 4 of 128 real forms have one: KKR
  and KnowBe4 in a question, Anthropic and Samsara in the note beside one. What the employer does with AI is no rule for him (IMC, Coinbase),
  nor is one on live interviews (Adobe, Marvell). He may have to sign it, so when in doubt it counts.
- **What the AI may see of a form** is `drafts.may_be_drafted`, and it says no unless a question is clearly about his work or his reasons. A
  promise, his family, an agreement, pay, places and hours never go there, nor does what he hasn't written down (weaknesses, career
  goals, gaps, why he left). An answer has to quote words that are really on his resume or in his facts (`is_quoted`), and they have to be about what was asked, for a No as well (`backs`). An answer that he approved goes only into that same
  question (`only_there`). Of 483 questions that 128 real forms leave open, 106 pass the gate, and 34 of them ask whether he has worked there.
  That last kind gets a No without the AI, so `worked_here` must be narrow: "employed by a competitor of Acme?" had passed.
- **The loop** (`runner.Helper.look`): each look at a page asks, in this order: a check whether you're a person? a sign-in? the
  application, and is it known whose? and only then, while it's `leading`, the next step (`way.next_step`), taken when two looks
  in a row agree. So a way on to the company's own page comes before the question about a stranger's form, and Apply before a sign-up
  on the job's own page. `_yours` hands over to Kush; it leads again on another page that's about this job. Only the tab it leads in
  (`front`) has a say: a sign-in left open in another once kept the card on "your turn".
- **Filling** (`forms.application`): fields are judged by the form or dialog they're in. Boxes that showed before Apply was pressed are
  never the application. A frame's address is read together with its fields: one that's blank now can be an advert's a moment later.
- **On the company's page Apply is pressed, not opened**: D. E. Shaw answers "session timed out" and HCLTech its home page when only the
  address behind the button is opened. That address is the fallback, once a press did nothing and no page is on its way (Siemens
  takes half a minute). On a listing it's the other way round: links are opened, which avoids adverts and new tabs.
- **Where one press can be the whole application, it's Kush's**: "Easy apply" and "Quick apply", an Apply that belongs to a form, any
  button on a listing, and Superset (his placement cell, where he's signed in; not known what its Apply does).
- **Everything goes through `hands.py`**: it never presses something that would submit a form, and sends no real Enter. A cookie notice
  gets a "no"; a bare "Decline" only when it stands in a small notice about cookies, because a job's privacy statement has one too.
- **It starts only on this computer** (`security.on_this_computer`, #93): at localhost, or at the phone link's address opened there, going by the
  sender that Tailscale's proxy names. The Guard in `main.py` judges before anybody has signed in, so it keeps to the stricter `is_local`,
  for which whoever comes through a proxy is a visitor. Don't make one of the two.
- **One window at a time** can use the browser profile he's signed in with. A second one ends with that reason, and the card shows it.
- **What the app shows** is the result file: `state` (looking, waiting, filled, ended) and `note`, in words for Kush.
- **The company's own posting** (`services/originals.py`) becomes the job's `twin_url`. Never loosen `way_to_posting` or
  `closing._twin`: a wrong link sends Kush, and the checks that close jobs, to another job. When in doubt they answer None.
- **Trying it on real sites:** replace `hands.carry_out`, so nothing is typed or uploaded, open each page once, and leave out Workday,
  SmartRecruiters, Rippling and Himalayas: they answered a headless browser with a bot check on 28 Dec. Tests use a made-up web in
  which every site has a name of its own (`tests/made_up_web.py`, started by the `helped` fixture); a new trap goes in there first.
