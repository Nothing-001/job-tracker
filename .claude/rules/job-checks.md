---
paths:
  - "backend/app/services/sources/**"
  - "backend/app/services/{catalog,catalog_boards,catalog_yc,closing,discovery,fetching,filters,fit,google_match,job_boards}.py"
  - "backend/app/services/{listing,notify,originals,posting_view,postings,ranking,registry,robots,same,source_labels,source_status,texts}.py"
  - "backend/app/{blocked_sites,check_sources}.py"
---

# How job checks work

Reviews, pay and the order of reviews are in `ai.md`. Which sites were tried, and why some aren't read, is in
`docs/project-log.md`.

- **Sources** (`services/registry.py`): `REGISTRY` lists every source, read or not, with how it's read, cost,
  restrictions and the reason for any that isn't (Discover → Sources → Every source; `docs/source-coverage.md` is the
  report). `BOARDS` are the search APIs and feeds a check reads: one row holds all there is to say about one (reader, key,
  plan, wording), and the check, Settings, the Sources tab and `check_sources --boards` read it. A new one is that row,
  its reader, a `use_<id>` switch in Preferences (and in `frontend/src/api/settings.ts`) and, if it needs a key, a
  setting with its line in `.env.example`; `tests/test_one_row_per_source.py` names whatever is missing. Company
  boards come from `sources.tokens.PLATFORMS`, one row per hiring platform: its name, reader, careers page, what its
  links look like, and its listing kind ("full" or "search"), which also sets the closing rules. A new platform is one
  row there plus its reader module. `record_checks` keeps each source's checks, failures, last success and last error (`SourceStat`), as long as checks read it.
- **One job, many sources** (`postings.PostingIndex`): a posting is stored once, by link (job-id query parameters kept) or
  company + title + place. On a company's own list, and where a search links to the company's own posting, the link says which opening
  it is (`key_of`, #114). Until 1 Jan 2027 a company's second opening with the same title and place was never stored: on 15 lists 57 ads of the last 45 days
  were missing, 30 of them without 3 or more years asked. What another site, or the company's second list, has under that name is one of them
  (`_namesakes`); its text and pay are only taken when there's just one. So an opening that only the second list has still doesn't come in when the
  first has one of that name. A link can change but keeps its number, so on one list one number is one job (`same._two_openings`). Not `external_id`: on
  Motorola's list that's the office. Other
  sources that list it go in `also_on`; a closed job's same company + title coming back sets `repost_of`.
- **One card for a job** (`services/same.py`, #87): listings that say the same job in other words are stored, and put under one of
  them: status `copy`, `same_as` the card's id (its own id: Kush said it's another job). `put_together` works it all out anew after
  every check, alert email and import, so a better rule mends old mistakes; `_give_back` first takes from a card what it had from
  its copies (`taken`: the company's link, the text, and pay that only they state), or they'd prove themselves. A query on `status` must know that copies exist: they're on no tab, and never
  reviewed, looked up or rated, but finding one again confirms it and its card (`seen_again`). **Rather one job twice than one job
  less** is Kush's wish: title words, numbers, level and city must agree, a company's own list is taken at its word, a listing that
  fits two of its openings stays alone, and the text only confirms or contradicts (Qualcomm's Engineer and Associate Engineer
  share 99% of theirs). Never drop a listing as a duplicate before it's stored: nobody would see the mistake. Before changing a
  rule, add the pair to `tests/test_one_card.py`, then run it over pairs of openings on one company's own list, which are
  different by definition (`docs/project-log.md`, 28 Dec). A dismissed job hides what's found of it later, not what stood beside
  it (`dismissed_at`), and a closed one hides nothing that the company goes on listing. A part of a title that is only the company's
  full name ("ION Group") doesn't count; a department after its name ("Acme HR") does. One ad that a company has put up several times is one job
  (`_one_ad`, #114: the same title, place and text, word for word; Bosch had one ten times), and its row goes on with an opening that is still listed.
  Texts that are 98% the same can ask for other years, and EXL has one short text for three jobs, so neither is enough.
- **One text for many companies** (`same.mark_templates`, #91): a site can make a page for each company from one template. On 28 Dec
  myinternships.in had seven on Kush's list with 61 to 80, and the first check that read blogs by itself spent 4 of its 10 pages on
  them: their Apply leads to the companies' general careers pages. When one site has the same text for 3 companies that have nothing
  to do with each other, each time with that company's name in it, `same_text` says for how many, worked out anew in `put_together`,
  by the expired ones too. The limit is 60% of the runs of four words: those seven shared 70 to 81%, and no other two on one site more
  than 37%. Such a listing has a card of its own (its long text would make it the card of a real job), a tag, 35 at most
  (`not_for_you`: below his minimum score, so off the list he sees until he lowers it), and no review or page read. Only for job
  boards and blogs: a placement cell writes all of its emails alike.
- **Alert emails** read by rule (`mail.alert_postings_rules`): `html_anchors` keeps the lines of a link, because LinkedIn's
  "jobs-noreply" emails have a whole job in one, the title and then "Company · City" (`html_links`, for job blogs, doesn't). Until #91 they were run together, and none of
  the 9 jobs from those emails had a company.
- **Reading many things at once** goes through `in_lanes` (`sources/lanes.py`): each server gets up to 3 lanes of its own
  and keeps its own pace, so none stands in line behind another's. A request looks at the waits before it queues and again when its turn has come
  (`polite._pace`, #112): the site may have refused another one meanwhile. A reader gives a description as
  `partial(_text, html)`, which runs only if somebody reads it: a check stores a few of the 60,000 openings it's shown.
- **A job is on its site's list by its link** (`closing._Listed.has`, #114), not by its title and place: 12 of 261 jobs on 15 lists stood there only because
  the company had another of that name, and five of the six that were asked about were gone. A link found elsewhere can have another form than the
  list's: Workable gives `/j/CODE`, the address bar says `/acme/j/CODE/`. So on a list of every opening the job's number in the link counts, too (#116). Not on
  a searched site: Workday has one number for a job in two places.
- **The number in a link** (`sources/lookup.py`, #116). A link from a blog or from Google can go on behind it (Eightfold's and SmartRecruiters'
  `/446706882405-2026-campus-hire-associate-engineer`), or be Greenhouse's form in a page of the company's (`/embed/job_app?token=7270660`). Where no number is found,
  nobody is asked: the job counts as open, or as missing from a full list. To look for more, run each platform's reader over all stored links
  (`closing.where_to_ask`) and see where it finds none, and ask about the jobs whose answers are always unclear (`closing.answers` in the check's report): a number with words
  behind it is a wrong one. On 2 Jan 2027 that was two and two of 4,109 links. Put a new form into `test_a_link_in_another_form_asks_about_the_same_job` first.
- **A notification names what an automatic check puts on the list Discover opens with** (`notify.note_matches`, #116), not what it found. Until 2 Jan 2027 a job
  that had waited for its AI review was never named: at noon that day four of five weren't. `JobPosting.matched_at` notes when a job, whichever listing is its card, was first
  there, so each is named once. The scheduler notes what's there before the check begins, without a word: a change of settings, or a check that Kush started, is no news.
- Taken-down jobs (`services/closing.py`) close only when separate signals agree. Full boards (Greenhouse, Lever,
  Radancy): missing twice and the job's own page or API says "not found". Full lists without a lookup (Ashby, Workable, Recruitee, Personio,
  Breezy HR, Teamtailor, Rippling, Zoho, `site:` readers): missing 3 times.
  Searched sites (Workday, Oracle, Eightfold, SmartRecruiters): missing twice, then "not found" on 2 different days.
  Himalayas, imported links and jobs that Google lists by the company's own page (`closing._by_link`) are looked up on a timer. A
  site that can't be read gets its jobs looked up once
  they've gone unseen for 3 days. Brakes: a listing under half its last size, or a check that would close over half
  of a source's jobs, closes nothing. A closed job is looked up again 2 days later. A job page that says "no longer
  accepting applications", "position filled" or "page not found" in its title, headings or opening lines counts as a
  "not found" answer (`closed_by_text` in `sources/lookup.py`). A job no check has confirmed for 10 days
  (`seen_at`, else `fetched_at`: `last_confirmed` in `services/filters.py`) leaves New for Discover's Unverified tab,
  is tagged from 4 days, and expires at 30; a check that finds it again brings it back (from expired only since #87). Lookups (40 a check) go only to
  jobs the settings show, skip a site that is in a bot-check wait or cool-down (`polite.resting`, each lookup's host in
  `sources/lookup.py` `CHECKS`), and ask a site that gave no clear answer about one job a check until it does (the
  report's `silent`). Per-job lookups live in
  `sources/lookup.py`; title searches for LinkedIn alert jobs (to find the same job on the company's own site) in
  `sources/find.py`.
- Descriptions: many sites list jobs without them, so a check reads up to `DETAILS_TOTAL` (400; 12 a site,
  `fetching.read_descriptions`), first for jobs the AI judged by their title, then by role, city and date. The rest are
  stored without: the next checks fill them in (`PostingIndex.undescribed`, `texts.fill`), and opening one reads it at
  once (`POST /api/jobs/{id}/description`, `texts.read_now`, `sources/describe.py`). Until 23 Dec nothing went back for
  them: when Kush added India, 1,340 jobs came in and 856 in New had no text, on top of the list, because a bare title
  covers all of its few words. `keyword_scores` now counts under `ENOUGH_WORDS` in proportion, and each check scores
  every listed job again on one scale. The AI isn't asked about a job whose description can still be read.
- Experience: `stated_years` (`services/fit.py`) reads the years a description asks for: the first number that really asks.
  "Up to 3 years", a degree's length, "a degree or 5 years", the company's history and what stands under "Preferred…"
  don't. When a job is read wrongly, add its wording to `tests/test_years_asked.py` first. From 3 years on, a job is
  above an intern, fresher or junior search (`over_level`): it's stored, but left out of New and Unverified, with their
  number under the list (`filters.left_out`; the switch `hide_over_level` in Settings → What to look for, on by default).
  No lookup or AI review is spent on it, and a check doesn't count it as new. Kush asked for this on 23 Dec: 701 of
  his 1,719 jobs in New asked for that much. The same rule hides internships (`fit.is_internship`), by the title or by what the
  text calls the job, when he turns `hide_internships` on; it's off by default. The word alone decides nothing: of 94 of his jobs with
  it only in the text, six were internships (29 Dec), and the others want one he's done, or offer one beside a job. A wording it
  misses goes into `tests/test_left_out.py` first. Pay asks the same question, because a stipend isn't a salary, so whoever has the
  text passes it on. A new reason to leave a job out goes into `left_out` and `DROP_REASONS`.
- Graduation years: `graduation_years` (`services/fit.py`) reads who a job is for ("2026 pass outs", "graduating by Spring 2027", "batch of 2026-27")
  from its title and text. When the year in Your details isn't among them, the job is shown with a tag, scores 35 at most and gets
  no AI review, like one above your level that you've chosen to see: `matching.not_for_you` decides both. Kush asked for it on 25
  Dec: 11 of 2,081 jobs named a year. A wording it misses goes into `tests/test_graduation_years.py` first. An ad that names
  his year isn't too old (`filter_reason`, which looks at the date last, because this may need the text):
  ION's and Qualcomm's 2027 programmes had been dropped for opening in September (#83).
- **Only ads elsewhere get too old** (`filters.on_its_own_site`, #113). Kush, 1 Jan: "If the listing is still there on the main website don't scrap those".
  A job on a company's own list, found by a search on the company's own page, or followed there, stays until the checks find it gone. Until then the 45
  days counted there too, and 12 of the 29 matches from companies' own lists would have gone within a month. Some companies leave openings up for years.
- Searches on Google (`fetching.google_searches`, `sources/plans.py`, #83): SerpApi and JSearch take turns through one list,
  JSearch from its end: role × city and India, and every second one for his graduation year. `Plan.searches` spreads what's left of
  the month's free searches over its days. Until 26 Dec each made one search a check, for the first three roles only, and in all
  of India once he'd added it: 16 of 240 used in December. **The wording decides what comes back** (26 Dec, one search each):
  "software engineer in Noida" 10 listed, none for him; "fresher software engineer in Noida" 9 of 10; "2027 batch fresher
  engineer" 8 of 10 naming 2027; "2027 graduate data scientist", or any role but the first, next to nothing. Try a new wording
  with the app's own reader and count what passes `filter_reason` before putting it in. One check with it on a copy of his data:
  12 searches, 20 new jobs on his list with repeats left out, 11 of the 12 reviewed at 50 or more. JSearch found the text of 1 in 3 jobs from LinkedIn
  alerts, so there's no lookup for those.
- Companies the app can't read are looked for on Google one by one (`fetching.out_of_reach`, every second JSearch search, about 65 a month): the "No public feed" group, and since #111 also those
  whose every list the last check left out on purpose: no board found, or the site opts out. PhonePe, Myntra, Atlassian and 26 others had counted as read, and nobody looked for them. The order is what counts, because a month hasn't enough
  searches for all 78: first those that paid on campus what Kush would accept, the best payer at the top. So each has its place in the month, and the role changes with the month. Search results can show a board that closed long ago (Greenhouse's for PhonePe): ask its API before believing them.
- The last day to apply (`fit.apply_by`, `filters.last_day`, #84): read from the text, in the wordings of 10 real jobs out of 4,600
  (`tests/test_deadlines.py`; add a new one there first). Past it, `not_for_you` keeps the job at 35: Cognizant's drive had closed
  on 9 Dec and stood sixth on his list on the 26th with 80, because the AI isn't told the date. On a company's own list a job seen
  after its day has been given more time. `add_to_board` hands the day to the application's deadline.
- When a job was posted (`filters.posted_on`): an ad on a job board can say so in its text ("Posted: 18/07/2026Views: 13"), and then that
  date counts if it's the earlier one, or the later day on which it says it was updated or still open (`fit.up_since`; a new wording goes
  into `tests/test_old_ads.py` first). Google's date can be when it last looked: on 31 Dec three ads of
  July stood 10th, 11th and 39th on Kush's list, though he hides what's over 45 days old. Only for boards: the text of a company's own
  posting says nothing about its age. Ask `posted_on`, never `posted_at`, for a job's date. Of a job's
  listings one that his settings show is the row (`same._as_card`), so an old ad can't hide a new one.
- A job on a page that only lists it (`filters.listed_on`; 200 of the 226 found through Google on 28 Dec): opening it, or adding it to
  the pipeline, reads that page once and looks for the company's own posting (`services/originals.py`, `job_pages.way_to_posting`),
  which becomes its `twin_url`, like an alert job's. A check matches such jobs to what their company's site lists, too
  (`closing._without_twin`), and follows a twin on a site that isn't one of his by itself. 10 of the first 19 were gone from the
  company's site while the blog still listed them: the row says "Probably gone" (`gone`), and a second "not found" on another day
  closes it. Such a job gets no review, pay estimate or notification meanwhile.
- A check reads up to 10 of those pages by itself (`originals.look_for_some`, #88; Kush said yes on 28 Dec), 4 a site: saved jobs, then
  the best matches; one that led nowhere again after 3 days. Only on `MAY_READ` in `blocked_sites.py`. A new blog goes there once
  its terms and robots.txt have been read and don't forbid it, never because it would be handy. What each check read, found and
  saw gone is `listings` in the report. The review from the blog's few lines counts until the AI has read the company's
  description (`ai_basis` None). A form (`job_pages.FORMS`) can be for several jobs, so the same one doesn't make two listings
  one job.
- **"Still open?" on live sites:** every platform with jobs to compare was checked against the sites' own lists on
  23 Dec: Greenhouse (404 for a job that's gone), Lever (404) and Oracle (an empty list) were read rightly. Two
  weren't until #71, so closed jobs stayed on Kush's list. **Workday** answers a job that was taken down with 403 and
  error code S22, "permission denied". **Eightfold**'s older API still has the record of such a job, so only the newer
  one counts ("Position not found"); Ericsson's closed jobs had even been marked as found at every lookup. With the
  fix, all 45 jobs on a company's list came back open and all 33 that weren't came back gone. SmartRecruiters and
  Radancy had no closed job to try; Himalayas answers lookups with a bot check. When a platform's lookups never say
  "gone" (compare `missed` and `gone` in `job_postings`), look at its raw answers for a job that's surely closed.
