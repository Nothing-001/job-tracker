# Project log

What was done and found, by date. It isn't loaded into Claude Code's sessions: `CLAUDE.md` points here. The rules for
changing the app are in `CLAUDE.md` and `.claude/rules/`.

## 2 Jan 2027, in the evening: the phone named one match of five, and that one was closed

Claude Code found two faults behind it and asked, and Kush said "Yes" (#116).

- **At noon.** The check of 12:48 put five jobs on the list that Discover opens with. The phone named one, "Associate Software Engineer Jobs at Qualcomm" (73), and Qualcomm had already closed it. The other four, with Graviton's Quantitative Analyst (83) first, had been found the night
  before and got their AI review only now. 580 more jobs waited for theirs, at 40 a check.
- **A notification named what the check had found.** Now it names what the check has put on that list, each job once. `matched_at` (migration 0020) notes when a job was first there. What's there when the check begins is noted without a word, so a change of settings is no news.
- **Tried on copies:** for the two checks of that day it gives five jobs at night, as the old rule does, and four at noon instead of one. From 27 December to 2 January 48 jobs came onto the list, by the settings of that day. None of them had been there before, left and come back, but the copies cover six days only, and a site that refuses
  the app takes its jobs off the list after ten. Two were another listing of a job that was there already.
- **Why nobody knew that Qualcomm's job was closed.** When a job blog leads to the company, a check asks the company at once (#88). This link goes on behind the job's number, `/careers/job/446706882405-2026-campus-hire-associate-engineer…`, and the app looked for the number at the end. It found none, asked nobody, and took the job for open.
- **Four of 4,109 stored links** were like that. Two on SmartRecruiters have words behind the number as well, and got no clear answer at any check. Tower Research's is Greenhouse's form in a page of the company's (`/embed/job_app?token=…`), and the app had closed that job after four checks without an answer: the company's list has another link for it, if it has the job
  at all. All four got a clear answer that evening: Qualcomm's and Tower Research's are gone, and the other two, which score 16 and 5, are open.
- **On a list of every opening the job's number in a link counts now, too.** Workable's list says `/j/CODE` and the address bar `/acme/j/CODE/`. A job that a blog had led to there would have been closed after three checks, without a question. None has been so far. Tried on the 1,228 stored jobs of such companies, with the open ones among them for a list: the number puts
  no job on it that its link doesn't.
- **Left:** when an automatic check fails, or the app is stopped in the middle of one, the jobs it had put on the list by then aren't named later.

## 2 Jan 2027, early in the morning: whose pay is it?

Kush: "Do the check", and then "Yes" to the two things it turned up (#115).

- **The check** (00:37 to 00:48, 811 lists, 58,155 openings, 40 reviews) was the first one with #113 and #114. It stored 1,400 jobs, 700 of them for New, and closed 36. WorldQuant's three jobs and Hevo Data's two, which had been dropped for their age before, came in. From the
  minimum score up no two rows look alike, and no list lost its jobs: 48 of 1,508 weren't on theirs any more. All of Workday's servers answered. 12 of the 15 names that nobody could try on 1 January are right, and Citi's and Synchrony's robots.txt keep tools off.
- **Amadeus** had another address. Its careers page leads to `amadeus.wd502`, which lists 6 openings in Bangalore. Its terms allow personal use and say nothing about automated reading.
- **Pay in New York, shown on a job in Bangalore.** Squarepoint's ad says "The minimum base salary for this role is $150,000 if located in New York". The reader took the amount and not the rest. HPE's, HP's, Cisco's and DocsDocs' did the same, and remote jobs of GitLab, Rubrik and
  Together AI would have. Now the words that go with a figure count: its sentence, and the heading above it. DocsDocs says "India: USD 1,500/month" in the same line, and that's what it shows.
- **Built on one set of ads, tried on another:** 7,481 ads with an amount from 60 job boards, then 8,770 from 295 others, of companies with openings in India. In every ad for India and elsewhere that gave another country's pay, the place stood in the sentence or the heading. So the
  currency alone doesn't decide: a job for Manila, New Delhi and Dhaka pays $1,100 to $1,900 a month, and that's right.
- **Also read wrongly until now:** MoonPay's "$250,000 equity grant" and PairSoft's insurance for "INR 400,000" as the salary (PairSoft's job scored 10 for it), "$6-to- $65 per hour" as $65, "1.8 lakh per month" as 1.8 lakhs a year, and
  "$75,000 - $100,000 USD annually" as $100,000, because the longest reading won and not the first.
- **Old reader against new, on all 20,301 texts:** 866 differ, each kind was read, and each is right now. One slip came out that way: a "Sign-On Bonus" in the next line had cost four jobs their hourly pay. Another one didn't, because no stored text has such words: "Monthly stipend + PPO of 12 LPA"
  would have been 12 lakhs a month. A second look at the code found it. Migration 0019 reads the stored texts again: 58 of 4,057 jobs differ. 10 have no stated pay any more, 12 have one that had none, and the 63 jobs that Discover opens with stay.
- **Left:** a job blog's "(Expected)" behind an amount still counts as the posting's own word (four jobs). "Estimated" doesn't. And what checks kept for the estimates can't be read again where the job itself isn't stored: Nextiva's Staff AI Engineer at 10 lakhs, of 28 December, is
  probably the sum of an insurance, and counts for a year.

## 1 Jan 2027, in the evening: what a company still lists stays on the list

Kush: "Recheck", and then, about jobs that leave the list: "If the listing is still there on the main website don't scrap those jibs" (#113).

- **The 45 days of "Hide jobs older than" counted for companies' own lists too,** unless the job names Kush's year. Microsoft's Applied Sciences (87), open at Microsoft, had three days left. Of the 29 matches in the default view that come from companies' own lists, 12
  would have gone within 30 days.
- **Now only ads elsewhere get too old** (`filters.on_its_own_site`). A job on a company's own list, found by a search on the company's own page, or followed there, stays until the checks find it gone.
- **On a copy,** as if every job listed now stayed listed: 63 jobs in the default view instead of 60 that day, and 51 instead of 37 a month later. Nothing leaves, and the six ads of July that job boards still show stay hidden.
- **What comes in at the next check:** the one of 13:28 had dropped 969 openings on 288 companies' lists for their age. Most aren't for Kush: of 100 stored ones that had gone the same way, 67 ask for three years or more or are internships, and three reach the minimum
  score. The rest will wait their turn behind the 178 that the AI has yet to review. On 15 lists read that evening half of the old openings had been up for 135 days or more, and a quarter for over 14 months.
- **The other way round, too: open jobs that never came in** (#114). A company's second opening with the same title and place was never stored. That was known since 28 December, but not how many there are. On the 15 lists, 86 openings of the last
  45 days weren't stored for their name. 29 of them are the same ad once more, word for word (Bosch has put up one for a Calibration Engineer ten times). The other 57 the app never showed, and 30 of those don't ask for three years or more. In seven cases the stored one does, and another
  doesn't: Texas Instruments' Applications Engineer, Honeywell's Software Engr II.
- **And jobs that are gone, kept up by a namesake.** A check found a job on its company's list by its link, or by its title and place. 12 of 261 jobs on those lists stood there only because another opening has their name, and five of the six that Claude Code asked about were
  gone. Their age had hidden them in the end. Without that they'd have stayed for good.
- **Now an opening is its link,** for storing it and for finding it again. What other sites have under its name still goes with it, and one ad put up several times is one row, which goes on with an opening that's still listed. Word for word, because of the 16 pairs of texts that are 98% the same
  six ask for other years.
- **Tried on a copy, with the 15 lists and half a day between the checks:** 243 jobs came onto New instead of 138 with the first change alone, the second check brought nothing, and no two rows among the matches look alike. The gone ones that were on New closed after two "not found", and their namesakes stayed. Below the minimum score 70 do until their texts are read, 12 a site at each check. Texas Instruments' Test Engineer,
  whose link had left the list, went on by itself as the same ad's other opening, with its review.
- **Siemens' software site stays unread.** It lists 88 openings in India, and its robots.txt allows reading, but its terms of use don't. Claude Code read the list once before it had read the terms. Terms come first.

## 1 Jan 2027, at noon: the first check with the new companies, and a notification without pay

Kush: "check". Then, with a picture of the phone: "Pay is not shown in notifications fix thus" (#112).

- **The check** (12:51 to 12:58, 811 lists, 55,072 openings, 40 reviews, 36 estimates) stored 34 jobs. 22 are from the new companies, and none of those reaches the minimum score: NetApp's System Engineer has 37, Headout's Software Engineer in Test 33.
  The estimates moved as they had on the copy: Oracle's Software Developer 1 from 12–19 to 20–32 lakhs, Qualcomm's 2027 software engineer from 15–23 to 22–34, EXL's data scientist from 8–12 to 6.5–10.
- **Workday refused 62 of its 87 lists** with bot checks. All 67 had been read twelve hours earlier. In between a script had asked 150 of its sites for a robots.txt (see below), which may have had a part in it, but 57 of 67 refused on 28 December, too. Of the
  16 names that nobody could try, Comcast's is right (22 openings). The other 15 are still open.
- **"1 new strong match", and no pay.** The notification shows the pay that is known, and nobody had looked at this job's. A check makes 36 estimates, the best matches first. The campus list had 50 to be made again, and 30 of the places went to those. Jobs without
  any pay come first now. Tried on a copy with Claude: six of the seven that had none get one (the seventh is a job in London).
- **That job wouldn't have been announced at all.** It comes out at 4 to 6 lakhs, and the slider starts at 12. Two better matches hadn't been named for the same reason. A job whose pay isn't known stays on the list, so it had got through. Of the last five days' new
  matches 2 to 10 a day pass the slider. Where there's still no pay, the notification says "Pay not stated".
- **The pay comes first in the line.** Folded up, a notification shows one line, and that job's company and title have 90 letters.
- **Refused, and asked again two seconds later.** 7 of the 36 bot checks came after the app knew: it looks at the waits before a request queues for its turn, and another one's answer came in meanwhile. It looks again when the turn has come. The same with "slow
  down": what was in line went out regardless. In a simulation five lists of a company that refuses get one request instead of five, and ten companies on a data centre three instead of ten.
- **Protegrity** has moved from Ashby to Greenhouse. The job it had listed on both stays one job.
- Two companies stood in the campus list twice, once by an older year. It has 681 now.

## 1 Jan 2027, early in the morning: who hires at Kush's campus, and for how much

Kush, with a PDF: "These are some of the companies which generally come on out campus and their payscale use it to better your findings and also add the companies relevant to me" (#111).

- **The list** has 13,606 offers from 2019 to 2023 on 334 pages, each with the student's name. Only employer, year and pay were taken out of it. The 681 companies with three offers or more are in `campus-pay.csv` on the laptop, and
  nothing of it is in git.
- **The estimates were a third too low at the companies that pay best.** Of the 159 jobs on Kush's list 61 are at a company with campus pay, and the middle of an entry-level estimate stood at 0.68 of what that company had paid. Claude made 51 again
  next to it: Qualcomm's engineers went from 15–23 to 20–32 lakhs, Oracle's Software Developer 1 from 12–19 to 18–28, Micron's from 11–16 to 15–22, EXL's data scientists down from 8–12 to 6–9, and Accenture, Wipro and IBM hardly moved. The middle is
  at 0.85 now. It can't be checked against stated pay: only four companies on the list state any for freshers, and those hire by the thousand or have a job site's guess.
- **The free backups** went by the figure alone at first (Accenture 10.6–17 lakhs), because the caution about mass recruiters and support jobs stood in the general instructions. Next to each figure it works. On 20 jobs they land 17% from Claude with the list and
  18% without, because they see Claude's estimates of a company's other jobs either way. Where there are none, the list prevents a big miss: Microsoft at 40–64 lakhs instead of 12–19.
- **54 companies are new.** 285 names were asked about at eight hiring platforms and Lever's European server. 20 have a list that was read that night and is theirs: BNY (124 openings in India), Nagarro, Lam Research, Experian, Wabtec, Arista, NetApp, HSBC and
  others. A board's name proves nothing: "clear", "confluent", "slice", "shield" and "veritas" belong to an airport service, a health company, a pizza chain, a defence firm and a Finnish insurer. 16 more are on Workday (Citi, Wells Fargo, F5, GE Vernova,
  KLA, Vanguard…), whose servers answered with bot checks that night: their names come from links in search results, so look at the first check that gets through. Postman has moved there, and that one was read.
- **18 can't be read:** Intuit's and Biz2X's terms forbid it, and Palo Alto Networks' don't clearly allow it. Barco, Axtria and PayU are on SuccessFactors, GoKwik on Keka, and the rest fill their lists in by script or have no page that could be found. Kula, where CleverTap is, forbids robots in its terms. EY and Genpact answered 403 and were left out.
- **29 companies had been forgotten.** Their job board can't be found (PhonePe, Myntra, Atlassian, Urban Company…), so nothing was read, and since they counted as readable, they weren't looked for on Google either. They are now, in the order of what they paid on
  campus, and so is a company whose site opts out. Names with brackets had never matched what Google brought ("Info Edge (Naukri)"), and "Ola" would have matched "Coca Cola".
- **A gap in the waiting rule.** Workday had refused, and a script that asked for robots.txt files by itself went on to 150 more of its sites: the client looked at the waits for every address but that one. It looks for all of them now. The app had never asked that way.
- Beside it: "Dir, Engineering" is a director's job, and SmartRecruiters' "Hyderabad, , India" is "Hyderabad, India". And the animation test that "fails now and then on a busy computer" failed twice in a row, with the code from before, too: it clicked while the list
  was still at opacity 0, and what can't be seen doesn't fade out. It waits for the list now.

## 1 Jan 2027, at night: two misread ranges

Kush: "the check is done", and then "Fix both" (#109).

- **The first check with the rules of #108** did what it should: 52 jobs have pay that only a job site gives, and none scored low for it. Nine more reached the minimum score, because such a low figure doesn't keep the
  AI from reviewing them any more. Two mistakes showed that are older than these rules.
- **"UG Batch of 2026-27" was read as 2026 alone.** So a drive for 2027 was marked as one for other years, which means 35 points at most and no AI review. A second year in short, behind a dash or a slash, counts now.
  "2024–26 Batch" hadn't been read at all.
- **"Compensation: 10,051.00 - 15,567.00 per month" was read as 10,051.** Where no currency stands beside it, an amount could have no decimals, so the reader stopped there and saw neither the top nor the period. Since
  #105 that matters more: "50,000.00 - 1,20,000.00 per month" would have been 6 lakhs a year for certain, and the job scored 10.
- **On all 3,011 texts stored since 11 December** the old reading and the new one differ for five jobs, and each time the new one is what the text says. In 12,000 made-up texts about years, none that let 2027 in shuts
  it out now; in another 12,000 about pay, only ones with decimals are read differently. Migration 0018 gives the two stored pays their top figure.

## 1 Jan 2027, at night: what only a job site says

Kush: "do all which u deem right", to what the two lowest pays had brought up (#108).

- **What was found:** with 12 lakhs as the lowest pay to accept, 24 jobs were off New that would score 40 or more. For most of them the pay stood only in the salary field that a job site fills in for itself: two
  campus hires at Qualcomm for 2027 had ₹6 to 9 and ₹6 to 11 lakhs from jobleads.com, and their texts name no pay. The app took that for stated by the posting. From another listing of the same job, such a figure
  hasn't been certain since #103.
- **Now** the company's own salary field counts as before, on its own page or hiring platform. On a page that only lists the job, the text comes first, and the site's figure is that site's word: the row shows it, the
  details name the site, and it lowers no score. If the text names about the same top (a tenth more or less), the figure stands: the field has a range where the text's reader finds only its end ("$240–$280 USD/hour").
- **Migration 0017** gives the stored jobs what a new one gets: on a copy, it agrees with `postings.pay_of` on all 132 pays from sites with such a field. 54 change, four of them to another amount, which their
  text names, and 12 jobs come back to New. None leaves.

## 31 Dec 2026, late at night: could it be better?

Kush: "can the code or anything else be more optimized or made better in terms of architecture and all look into it once", and then "bulid all 5" (#106, and the pay rules in #107).

- **What was found:** no import cycles, no code that nothing uses, none that stands twice, no function over 57 lines, no known hole in a package, and 0.2% of one processor core at rest. So nothing to rebuild.
- **The list was made twice, each time you looked.** Discover and the Pipeline page each work out New from every stored job, and the menu's number did the same at that moment. Kept until something changes
  (`listing.tab_to_show`), Discover's rows stand there after 0.14 s instead of 0.56 (0.35 s right after a change), the Pipeline's numbers after 0.07 s instead of 0.47, and a step of a slider is answered in 0.27 s
  instead of 0.44. It takes some 10 MB. After 62 random actions on a copy, the kept list was each time the same as one made from scratch.
- **Grouping took links and texts apart again for every pair** of listings: 1.4 s now instead of 2.3, and all 2,603 jobs end up the same, from where they were and from nothing.
- **The log's lines have their time** (`backend/log.json`). What the installer and the website's build print at a start still has none; the line above it does.
- **Six of the app's commands did their work whatever they were asked:** `app.deps --help` started the installer (while this was looked into; nothing changed), and `app.rotate_secrets --help` would have gone on to
  make new secrets. They ask `commands.asked` first now.
- **mypy** looks inside functions without type notes, too. It found nothing.
- **What a pay means is decided in one place** (#107). A job's pay was a loose bundle of words, and seven modules of the server and the website each worked out from "source" and "confidence" whether it's certain, an estimate,
  or neither. That's how the count under the slider went wrong (#104). A job keeps its `Pay` now, `services/pay.py` answers every question about it, and the website shows the words it's sent. Nothing looks different: for all
  551 stored pays and 20,000 made-up ones, the old website's words and the new ones are the same, and the same round of storing, typing, grouping and estimating leaves the same 3,003 jobs.
- **Measured and left:** checks in a process of their own (while a check reads, Discover isn't slowed; for some seconds while it sorts, 1.6 s instead of 0.2), two AI requests at a time (a minute less for a check
  that nobody waits for), GitHub's tests in two halves. Playwright's own waiting looks only every few hundred milliseconds: it made 0.6 s look like 0.9, so measure inside the page.

## 31 Dec 2026, late at night: two lowest pays

Kush: "the min pay setter in setting doesnt reflect in the discover page slider", and then: "build 2 columns in settings one which will rate jobs very harshly if job below that pay and one
for the slider" (#105).

- **Why the two were apart:** the score goes only by pay that's certain, and the slider by estimates too, or it would do nothing: of the 138 jobs on New, 133 had only an estimate. With the slider at the 12 lakhs
  that Kush had set in Settings, 79 of them would have gone, 78 by an estimate, 10 of the first 20 among them. Leaving out only certain pay would have taken one.
- **Now** Settings has both, side by side. "Lowest pay you'd accept" rates as before, but harder: 10 at most instead of 35, also when another reason is named first. "Min pay slider starts at" lowers no score.
  It's at any until Kush sets it, so nothing on New changed.
- **One rule for what counts as a match:** the menu's number, the Board's and the notifications each worked it out themselves. They ask `listing.matches` now, which is what Discover opens with.
- **On a copy of the data:** of 38 answers of Discover, only the scores of jobs that surely pay less than 12 differ. What it opens with is the same.

## 31 Dec 2026, at night: the pay that only another listing states

Kush: "fix the pay for those two jobs too" (#103).

- **The two:** Gartner's Associate Forward Deployed Data Scientist showed the AI's 5.5 to 8 lakhs, and BonusHub's Data Scientist nothing, though each had another listing on its card that states pay
  (₹5.5–6.5 LPA on fresheroffcampus.com, ₹12–24 LPA on jobleads.com). A card took a listing's link, text and review, and only pay that Kush had typed.
- **It isn't the company's word.** Both figures are from the salary field that Google shows for those sites. Gartner's posting says "competitive salary", and the listings' texts name no figure. So such pay has a source of its own
  ("listing"): it takes an estimate's place, names the site, lowers no score, and goes when the company or Kush says what the job pays.
- **On a copy of his data,** with the old and the new code side by side: those two jobs differ, in their pay alone. The list, its order and the real figures behind the estimates are the same.
- **A count that was missed** (#104, "Yes, fix it"): the line under the Min pay slider says how many jobs it left out "only by an estimate", and counted all that isn't certain. Until #103 the two were the same.
  So it would have counted Gartner's pay, which its row shows as stated. `pay.is_estimate` says now what an estimate is; an ad that calls its own figure one ("estimated ₹2.4 LPA to ₹4.2 LPA") still
  counts. Of 2,440 answers of the list on that copy (each tab, origin and slider position), 216 differ, all in this count and by one: 41 of 48 below ₹7 LPA instead of 42.

## 31 Dec 2026, at night: pay ranges without their dash, a dead board, and GitHub's second run

Kush: "Anything left", and then "Yes do all" to the three things that were (#102).

- **Pay:** ads found through Google can lose every dash on their way (five from shine.com, one each from placementindia.com and stuket.in). "Salary: 5L7L a year" was read as
  7 lakhs, stated by the job: 7 of 2,447 texts, one of them 6th on his list. Two amounts of one kind with nothing between them are a range now. Read with the new
  rule, those seven change and no other. Migration 0016 gave the stored ones their range, and the seven figures that estimates of other jobs are made beside.
- **What was looked at and left:** four texts lost the dash in "0–1 year" as well ("Freshers (01 year)"). It's read as 1 or 2 years, and hides no job. An ad with "\*\*Salary:\*\* 50,000  70,000
  per month" isn't read at all, because of the marks; its estimate is about right.
- **A dead board:** `remotewoman` ("Upsun (via Remote Woman)") left the list. It never gave a job, and Upsun's own board is read. Off the list it would still have shown as failed, for good:
  the page of all sources counted 22 results of sources that no check reads any more, so Greenhouse said "2 of 371 failed on the last check". A check drops them now.
- **GitHub:** each merge ran the same tests again on `main`, 59 of the last 100 runs on 23 Dec. `main.yml` asks first whether the merged files are the ones that passed in the pull request. By hand, it
  says yes for #100 and #101, and no for the 12 merges before them, whose runs never started. If it can't tell, the tests run.

## 31 Dec 2026, evening: the pay in notifications

Kush: "can you add the pay in notifications too" (#101).

- **What it says now:** "Oracle — Software Developer 1 (0–2+ Years) (87) · ≈ ₹12–19 LPA AI est.", for each of the three matches that a notification names. The words are the ones on the
  job's row: the server's and the website's agree on all 347 pays stored that day, and on 4,000 made-up ones. A check estimates the pay before it notifies: the
  8 matches that the check of that day brought all had one.
- **Titles are cut at 60 letters** (141 of 2,460 are longer), or a phone would show the title and no pay.

## 31 Dec 2026: another check, and old ads that looked new

Kush: "check". Two more job checks had run by themselves (30 Dec in the evening, 31 Dec at 15:10). Then: "Yes, hide them" (#100).

- **The check:** 154 new listings, 107 of them jobs that fit, 35 at his minimum score or above. 42 jobs closed, Salesforce's 2027 programme, Stripe's new-grad job and
  Hevo's backend job among them, and 5 came back. #99 did what it should: Honeywell's three jobs have their texts, and of the new jobs whose text has the word, none is an internship.
- **Old ads:** one recruiter (Pagaar India) had five ads from July on his list, three of them 10th, 11th and 39th. Their text says "Posted: 18/07/2026", and Google gave
  7 or 24 December, or no date. 17 of the 453 stored ads from job boards say when they were posted, in ten wordings, and each is read rightly. The date in the text
  counts now, when it's the earlier one: 6 of 2,570 jobs become too old (the five, and one of GalaxEye from July), and 13 show another date.
- **What a review of it found:** the first version hid two ads of Thales from November, whose text goes on "we last checked it was still open on 4 Dec 2026". That counts, too, now. And
  it would have taken "We published our annual report on 12 June" for the ad's date. In the 1,994 texts from companies' own lists, all 101 dates that the rule finds are posting dates.
- **Not for a company's own list:** 32 jobs at Valeo, Hitachi and Rolls-Royce give a date over 45 days ago in their text, two of them in 2023. There the list decides, and not the text.
- **Seen, and left:** the Greenhouse board `remotewoman` ("Upsun (via Remote Woman)") answers "not found" since 30 Dec. One job in London (Databricks) has India as its place.
- **GitHub's checks ran again,** for the first time since 23 Dec. One browser test of #85 failed there twice: it began to count what fades out before the page it had
  opened was there, which only shows on a slow machine (it failed on the laptop, too, made 6 and 12 times slower). The app itself did it right at 16 times slower. The test waits now.
- **On Postgres the tests stood still** until GitHub stopped them after 15 minutes, without a word about which. A test had made an account's settings and not saved them, and the
  request that it made next waited for them, which SQLite doesn't do. It saves them now. A test that hangs for 90 seconds says where every thread stands and ends the run
  (`faulthandler_timeout` in `pyproject.toml`). Then 1,631 tests passed there in 82 s, with the migrations 0013 to 0015, which had never run on Postgres.

## 29 Dec 2026, afternoon: a check, and two small faults

Kush: "do a check". One had just run by itself (15:07 to 15:13), so that one was looked at. Then: "Yes, fix both" (#99).

- **The check:** 774 sources in 383 s, 29 new jobs on his list, 40 reviews. 22 of 67 Workday sites answered with a bot check, after 0 and 2 in the two checks
  before; none of their 433 open jobs has 70 or more. Of 162 jobs that stood as closed by a check in any backup from 25 to 29 Dec, 6 have come back, each because its
  company listed it again.
- **Internships that he hides, but saw:** the switch went by the title alone. Four were on his list: Aftershoot's "Machine Learning Trainee (+PPO)" (sixth, with
  84), Ansi Bytecode, Zave and Shashwath Solution. Two more were below his minimum score. Now the text counts too, when it calls the job one.
- **How the wordings were found:** by reading all 94 of his jobs that have the word in the text and not in the title. Six are internships. The others want one he's done,
  or mention interns; five offer an internship beside a job, and those stay. 255 of the company lists that checks read, 20,043 jobs, showed which wordings were worth adding.
  The finished rule was then tried on the other 323, which had no part in it. Of 29,242 jobs there, 497 have the word only in the text. It took one for an internship, and that
  one is (Bolna's again). Of 349 whose title says internship, it finds 145 by the text alone, so a job that says it in yet another way still gets through.
- **Stipends as pay:** two of those six (8,000 and 25,000 rupees a month) were kept as what a job pays. None of his jobs had been compared with them yet.
- **Honeywell's jobs without a text:** 5 of 46. It publishes some with nothing but `ShortDescriptionStr`, which wasn't read. The three that are still on its list
  now have 377 to 810 letters. Nokia's one has a full text: checks don't read it because it's older than his 45 days, and opening it does.
- **Left alone:** his own Claude Code has an adviser (Opus) switched on, and the app's requests get it, too. Since 28 Dec, 05:20, 16 of 47 asked it, which takes twice the
  time and tokens. Claude Code switches advisers off on 5 Jan 2027.
- **Not covered:** Postgres (GitHub's minutes are used up until January).

## 29 Dec 2026, before dawn: the AI answers what a form still asks

After #96, Kush was asked whether the AI should draft the answers that forms still leave to him, for his approval: "Yes, build it" (#97).

- **How it went:** first as drafts on the application's page, each put in by a press. While that was being tried, a test's window came up on his screen by mistake,
  with a made-up company's form. He filled in the short questions, and wrote: "the example u gave i want you to fill the long answers based on what u know
  about me and my resume". He had seen the window and not the page, so that's where the answers belong.
- **How it goes now:** while the window is open, the server has the AI answer what's left. Long answers by Claude go straight into the form, outlined in blue, with a note to read
  them before submitting. A yes or no, a choice, a number, and what names something that isn't his wait on the application's page.
- **An employer's rule on AI.** The first version looked for one in the questions only, and only kept drafts away. A review of it asked: and the AI's
  cover letter, which goes in by itself? So the forms of 87 more companies were read (Greenhouse publishes them, one request each). Of 128 forms,
  four have a rule: KKR, KnowBe4, Samsara and Anthropic. The first version knew one of them, and took IMC's and Coinbase's notes on their own use of
  AI for one. Now the whole page and the job's description count, and none of the app's AI goes in. His December
  resume was written with Claude's help, which the app can't know, so the window says that this counts, too. In 2,269 job descriptions 21 have such a rule
  (BlackRock, Anthropic, SupplyHouse). The rule was written with these texts in view, so another wording can still slip through.
- **What the 87 new forms showed besides,** in the version in use: a list of years that starts at 1 got "10 - 15" for his 0 years, because of the 0 in it.
  His saved answer "Projects" went into two long questions on testing, because the word stood in them. Ten more answered half of a question, or something it
  didn't ask. Compared field by field, 15 of 2,053 answers changed with every detail given, and 10 with his own, all of them on purpose. The two questions on
  testing are from the first 41 forms: they had been measured with a made-up person, who has no saved answers.
- **What goes to the AI:** of the 483 things that the 128 forms still leave open, 72 are about his work or his reasons. Another 34 ask whether he has worked there,
  which is read off his resume. The other 377 are promises, privacy notices, relatives, agreements, pay, places, hours, and what isn't recognised.
- **Tried with Claude** on 66 of them, on 31 forms, with his resume and facts: 16 drafts, all true to them; 5 thrown out by the checks; 45 left to him, mostly because
  these jobs want experience that he doesn't have. The free backups, on 19 of the 66: 1 draft, 2 thrown out. Of seven questions that freshers often get (why us, a
  project, a language), Claude drafted four and the backups three.
- **The long ones, which nobody reads before they're typed:** 19 from 13 real forms and 19 that freshers usually get, for three jobs on his list. 27 went into the form, one waited over
  a word of the job's, and 10 stayed his (a time he failed, his final-year project, a production issue: none of that is written down). Each was read beside his resume, and all
  were true. The free backups made an internship into "a recent production issue", so theirs wait for him to read.
- **A second reader.** With the 255 characters that a one-line box takes, one answer began "I enjoy-proof aside, my record is this". No check on names and numbers finds that, so
  each long answer is read again before it goes in, by a request that knows nothing of how it was written. At first it held back answers that were only incomplete. Given six that had
  gone wrong that night among four good ones, it found all six and passed the four, three times out of three.
- **What had backed a claim that isn't true:** his own list of skills never to claim ("Docker" stood in it), and the job's description. Neither does any more, and a skill from that
  list stops an answer in any spelling. His facts also have stories marked "never put these in a resume, letter or answer". Left out, the AI told one all the same, because the
  same facts stand elsewhere; forbidden, it kept quiet about his work at Texas Instruments, which is one of them. So of these it tells what the resume tells.
- **On two real forms,** opened once each in an invisible window, with nothing typed or uploaded: Verista's, and Syndigo's, which stands in a frame of its own site. The long questions were
  recognised and marked in both. Rubrik's site refused such a window, and was left alone. Before this, nothing had been said or marked in a frame.
- **The whole way, once,** on a copy, with a made-up form: server, form filler, Claude. Two long answers were in the form after 32 seconds in one run and 56 in the other,
  three short ones once approved, and nothing was sent.
- **On the way:** "Needs you" had only ever grown; it gets shorter now as he fills things in. The card is there again after a reload while the window is
  open, which the app knows from a sign of life every ten seconds; on the phone it isn't, because its buttons work only on the laptop. A resume that he has
  attached himself isn't replaced any more. A resume without headings couldn't be made into a PDF. Groq's error texts named his account's number, in the log and on the screen.
- **Eleven more questions about an address or a name** are recognised ("Home Address (Street, City, State, Zip)", "Preferred Name"): of 1,558 things that the 128 forms insist on, 1,075
  are filled in with every detail given.
- **Overlooked until it was live:** Settings → Facts for the AI said "It is never put into an application form", which the long answers had made untrue. It turned up when the user guide, which
  said the same, was brought up to date (#98). When a rule changes, look for the words about it before the merge.
- **Not tried:** filling in a real employer's form.

## 29 Dec 2026, early morning: everything a form insists on

Kush had tried Siemens' form: "it worked but i want you to fill everything necessary except the passwords" (#96). Nine boxes had been filled
in and nine left to him, two of them passwords, and his citizenship left out on purpose.

- **The resume was one of the nine.** A job added from Discover has no version chosen, and the helper then took none. Now the newest one goes
  along, and the application says which.
- **No place for it:** street, state, postal code, citizenship, gender and date of birth have boxes in Your details now. Saved answers went
  into text boxes only; now also into lists and choices, when the form asks the same question. The language for notifications is English.
- **What employers insist on** was measured: Greenhouse publishes the questions of its forms (`?questions=true`), so 41 of them were read, for
  jobs on his list. With every detail given, the app would have filled in 315 of the 489 things they insist on, and now 349; 12 forms are
  complete. That's counted on the published questions, not by filling in the real pages. With his details as they were that night it's 285:
  notice period and expected CTC would add 14 each, current CTC 10, his last title and how he heard of the job 5 each.
- **Wrong answers came to light,** which is worse than missing ones. "Are you authorized to work in the United States?" got Yes, from what's
  true in India. "Will you require us to sponsor you to obtain work authorization?" got Yes as well. "If yes, please provide your employment details"
  got a country. A box for the 12th class's percentage got the CGPA, or the marks of the 10th, because the digits weren't looked at. A box "I am
  authorized to work in the United States" would have been ticked, and of two boxes, Yes and No, both. Two reviews found three of these, and
  one that the first version of #96 had brought in ("authorized to work without sponsorship" got No): the 41 forms don't ask everything.
- **What's left,** 140 of the 489: privacy notices (13 of 36 companies), where one would work (13), whether one has worked there before (8), skills
  (6), non-competes (4), relatives there (4), answers in one's own words (3), and single questions. Nearly every wording appears once.
- **Seen on one real Greenhouse form** (reading only): its lists are boxes to search in, whose options show once they're pressed. The helper
  used to type before it looked, which hid "Careers Site" from "Company website".
- **Not tried:** the upload and the list of countries on the real Siemens page. A copy of its first step is in the tests.

## 29 Dec 2026, night: words that are true now, and a repository somebody else can use

Kush: "also go through the frontend texts and remove outdated things and not necessary things too / also if i share the repo with
someone they should know how to use it" (#95).

- **Texts:** all of them were read, in the source and on 24 pages with his data. Outdated: how the AI picks its jobs (changed in
  #79), "once Gmail is connected" on an application though it is, LinkedIn and Naukri as the only sites whose text has to be
  pasted. Not needed: how to publish the Google app under two connected inboxes, comparing AI providers before anything is
  rated, the keys that the buttons show, and one sentence that stood 16 times in the table of sources (`docs/source-coverage.md`
  has the long version). And ten companies were called by the title of their careers page ("Careers at KKR", "Rubrik Job Board"):
  nine in the list, and one because only Greenhouse's reader put the board's own title before the name in the list. Jobs that are
  stored already keep the old one.
- **For somebody new:** the README opens with "Start here", from what to install to the first job, and **Install Job Tracker.cmd**
  does the setup with one double-click. It makes `backend\.env` with a secret of its own, so nobody has to invent one.
- **Tried on a fresh copy** with a made-up person, on another port, without scheduled checks or backups: 81 to 85 seconds, though this
  laptop had packages cached. The first page said "Welcome back" when nobody had an account yet: now it makes one. And the empty
  Pipeline points to the resume, the search and Discover. A first check of two companies took 3 seconds.
- **The installer, run again:** the first version put packages and a new website under a running app. Now it only opens an app that
  runs. Each of these stops it with a message of its own: a ZIP that wasn't unpacked, no Python, no Node.js, a website that can't be built.
  It takes Python 3.14, which the checks run on, though python.org offers 3.15 first; all pinned packages have ready-made builds for
  3.12 to 3.15, so another version will do where 3.14 isn't there.
- **Without an AI** a newcomer's list looks empty at first: of 153 jobs that the AI gave 50 or more, 3% get 50 by keywords, 76% get 20.
  So the README and Discover say what's normal. The README had also promised that the data stays on the computer, and that all but the
  scores works without an AI. Neither is so: what the AI reads goes to it, a daily backup goes to OneDrive, and nothing is written without one.
- **Before sharing:** no key, password or private file was ever committed (all 439 files of the history were searched), nor his email
  addresses, phone number, college or grades; only his GitHub address. What does go along is this log and the notes for Claude Code,
  which name and quote Kush.
- **A downloaded copy:** Windows marks every file that comes out of a downloaded ZIP, and asks before it starts the app from marked files
  (tried with a stand-in for the start file: nothing ran until somebody answered). The mark stays, so it would ask at every start, at login too.
  With **Unblock** ticked on the ZIP before unpacking, no file has the mark. The README says so.
- **Not tried:** the whole way on another computer, with the downloads of Python and Node.js.
- **Before autumn 2027:** Windows 11's yearly update of 2027 turns VBScript off unless somebody turns it on again
  ([Microsoft's answers](https://techcommunity.microsoft.com/blog/windows-itpro-blog/vbscript-deprecation-frequently-asked-questions/4581478)).
  The app starts through `Start in background.vbs`, from the installer, after a restart and at login, so that needs another way by then.

## 29 Dec 2026, later: a new account on the way to the application

Kush, after a try on a Siemens job: "it is treating some page as sign in page even if it is stating to form an account and for
that telling me to fill all the details required which is the job of fill application button it can skip out on password which i
will fill by myself and also submit by myself" (#94).

- **What was wrong:** any page with a password box was taken for a sign-in, and all of it was left to him. Siemens' page is
  step 1 of 4 of its application: name, phone, address, work, education and resume, with two password boxes in between.
- **Now each form is judged by itself.** One that wants a resume is the application, passwords or not. One that asks for your
  name with the password, or for the password twice, makes an account: it's filled in, and the way goes on afterwards. A
  plain sign-in stays his, and so does a stranger's sign-up. Passwords are never typed and never read.
- **On Siemens' page, tried with his details on the list of its fields:** 10 of them are filled in. State, street, postal code,
  last position, language and visibility are left to him, with the passwords. The page itself was opened once, to read it,
  and nothing was typed there.
- **Found on the way, each with a test:** "Location" under work experience and education would have got his home city. "Is
  current position?" would have got "No" from a title such as "Technology Intern". A list whose "Select a country" has a
  value of its own was passed over, as if something was chosen. A box that says it's to be left empty would have been
  filled in. And a sign-in left open in one tab kept saying "your turn" after the application was filled in the next.
- **Not tried in a real window:** Siemens' page after the change, and Workday's sign-up, whose pages aren't opened by program.

## 29 Dec 2026: Fill application at the phone link's address

Kush: "also the localhost only features are they fixed", then "Yes, build it" (#93).

- **Only one was left.** On a copy of his data, 23 of 24 addresses answered alike at localhost and through the link. The
  other is the API docs, closed on purpose. Fill application, with "It's theirs, fill it in", was refused at the link's
  address, also when he opened that on the laptop.
- **The README was wrong about it:** it said the app can't tell when the link is opened on the laptop itself. The
  laptop's `.ts.net` name leads straight to its own Tailscale address (Edge, Brave and Chrome, each with a fresh
  profile), and Tailscale's proxy names the sender.
- **A visitor can't pass for the laptop.** Tailscale 1.106.6, the version he has, writes `X-Forwarded-For` itself
  (`addProxyForwardedHeaders` in its `serve.go`), and uvicorn takes the last address in it. One counts only if it's in
  Tailscale's ranges and a socket can be bound to it: that took both addresses of the laptop, and none of the 25 of other
  devices.
- **From the phone it's still refused:** the window opens on the laptop, where he signs in and presses Submit.
- **Seen at the real link** the same night: Kush pressed it there, and the window opened. With a VPN, WARP or a browser's own
  secure DNS, the request may go out to a public relay and back: then it's refused, as before.

## 28 Dec 2026, late: a form that only a listing leads to

Kush: "Yes, build it", to a warning for forms that only a job blog links to (#92).

- **What was wrong:** the first check that read blogs found a Google form for IndiaMART's campus drive on yohire.in.
  The app took it for the company's own page, because Google Forms counts as a place where applications are taken.
  Fill application would have typed his name, phone number and resume into it, though nobody had checked who made it.
  Any page with a full application form was filled in as well, whoever had put it there.
- **Now** the helper types only where it's known whose page it is: the company's own site or hiring platform, what one
  of these leads to, or the link he gave himself. Any other form it opens, types nothing, and asks. His yes comes from
  the application's page, because a button in the window could be pressed by the site's own scripts.
- **On his data that evening:** one job of 2,340 leads to such a form (IndiaMART's), and none of his 19 applications.
  The real form was never opened by program: it was tried on made-up sites in a real browser, with a sign-in on the
  way, a form in a frame of the blog, and an answer left over from another form.
- **Found on the way:** docs.google.com, sites.google.com and accounts.google.com count as Google's own site by their
  name, so a form for "Google" would have passed, and one after a sign-in as well. A form in a frame of a blog has the
  blog's address, not the form's. And a form that a check found on a blog page Kush had imported himself is no link of
  his. A second look at the finished work found the last two ways in, each with a test now.

## 28 Dec 2026, evening: what the first check that read job blogs found

Kush: "the check is done", then "Yes, fix them", and "also can we add a pay slider on discover page" (#91).

- **The check** (20:21, 774 sources, 394 s): 704 of 707 that have a feed were read, and all 67 Workday sites answered,
  57 of which had answered with a bot check that morning. AMD and Schneider Electric have never answered from this
  network. Enterpret had moved from Greenhouse to Rippling (12 jobs there, two of them internships in Bengaluru). 31
  new jobs, 40 reviews, 12 jobs closed. 4 closed ones came back: each had been missing from 5 or 6 checks and "not
  found" on two days, and its company lists it again.
- **10 pages of job blogs read by itself.** Cisco's own description came in (its review went from 92 to 86). Stripe's
  job is gone, and its board says so too. HCLTech's page was found but gives the app no text. IndiaMART's is a Google
  form that answered 401. Six led nowhere: one site answered 503, one page names only HCLTech's portal for freshers,
  and four were made from a template.
- **One text under seven companies' names,** all from myinternships.in: "Graduate Software Engineer (Entry Level)" at
  Boston Scientific, PhonePe, Philips and others. The page of the first is dated 20 June 2026, and its Apply leads to
  the general careers page. The AI had given them 71 to 83. Of 2,177 stored texts this was the only such group. Of the
  1,323 pairs of unrelated companies' listings on one site, these 27 share 70 to 81% of their text, and no other pair
  more than 37%. The site's Thoughtworks listing has a text of its own, so it isn't marked.
- **ION's job was 2nd and 4th on his list,** because one title ends in ", ION Group, India" and "group" counted as a
  word of the job's name. With the rule changed, 27,140 pairs of openings from companies' own lists gave the same
  answers as before.
- **LinkedIn has two kinds of alert email.** "jobalerts-noreply" links the title and puts the company after it.
  "jobs-noreply" puts the whole job in one link, and the app ran its lines together: 9 of 9 jobs without a company,
  since the rules began to read them on 14 Dec. One such email was read, with his permission, to see how it's built.
- **The pay slider.** All 131 jobs he saw had a pay, 116 of them only by an estimate, which he doesn't trust. So it
  goes by the top of the range, starts at "Any", keeps jobs whose pay isn't known, and says how many it leaves out and
  how many of those by an estimate: from 12 lakhs a year, 64 of 123, and 52 of those by an estimate.

## 28 Dec 2026: the documents checked against the code

Kush: "review the docs thoroughly please". Everything was read from start to end: the README, the rules, this log, the source
report, the guide, the course and the page on harness engineering (#89, #90).

- **About 60 passages in the guide and the course were out of date, and about 30 here.** Nearly all had been right once. The ones that could
  mislead: AI requests "go through Claude Code" (at its limit they go to Groq or Cloudflare); "turn the VPN off and press Check now"
  after a bot check (the app waits six hours either way); every job leaves New after 30 days (only one that no check has confirmed);
  Python 3.11 (the code needs 3.12); and an exercise that would have made migration 0010 a second time.
- **Workday sites couldn't be read 516 of 1,537 times** by the app's own count (`source_stats`), in bursts. The README said "on most checks".
- **What found them.** A script that looked up every name in code letters and every bold label found almost nothing: those had been kept
  up. The mistakes were in numbers, in lists of companies and in sentences that contradict each other, so the text had to be read.
- `tests/test_docs.py` now compares the README's numbers, defaults and list of files with the code.

## 28 Dec 2026: a check reads the job blogs itself

- **The first check with #87** (08:15, 774 sources, 319 s) put 31 listings under 27 rows. All were read one by one, and each row is one
  job. Of the 17 jobs that left New, 14 are on another row and 3 had closed.
- **Still twice:** recruiters' write-ups of two Qualcomm campus jobs. Google names the recruiter as the employer (Hiring365,
  codingcircle). Only 4 of 313 jobs were like that and their titles differ too, so nothing was built for it.
- **57 of 67 Workday sites answered with a bot check.** Good days have 0 to 14, 20 Dec had 59 and 24 Dec 53. The 54 job pages opened
  with a headless browser that morning, some on Workday, may have added to it. Never open Workday's pages by program again.
- **Kush: "Yes, build it"**, to checks opening job blogs' pages by themselves (#88). 76 of his 120 best matches had been found on
  somebody else's page. For 25 jobs on New, the blog's terms don't forbid it and the company's posting wasn't known.
- **Tried on five of them,** through the app's own reader, on a copy (15 s): three led to the company, none was gone. Cisco's description
  went from 185 characters to 8,838. IndiaMART's is a Google form, HCLTech's its own page. No two jobs were put together
  because of it. That can happen now, when two listings lead to one posting.
- **A browser test that failed once** (deleting a job from the pipeline, then dismissing it) had found an old bug: a list asked for
  just before Dismiss came in just after it, and put the job back until the next reload. The order of requests in Playwright's
  trace showed it, 16 ms apart. A test now holds the answer back on purpose.

## 28 Dec 2026, later: one row for one job

Kush: "there are some duplicate job postings too, specially from the google search apis; is there any way to handle them while not
losing actual different jobs".

- **His list that morning:** 2,075 open jobs, 341 of them from Google, job boards and alerts. 255 pairs with at least one of those looked
  alike; read one by one, about 17 were the same job. Qualcomm's campus jobs took seven rows; now they take four.
- **What the old rule did** (`postings._reworded`, 26 Dec, gone now): with the same title, it dropped a listing before it was stored. That
  missed most, because Google's sites word a title their own way ("2027 Campus Hire - Engineer, Software" for "2027 Campus
  Hire_Engineer_SW"), and one says New Delhi and another Bengaluru of a job whose text names four cities. And it lost real jobs: of
  the 7 listings on his list it would have dropped, 2 were another opening (Cisco's 2031250 and Barclays' "Software Engineer AI").
- **Why the text can't decide:** different openings of one company share up to all of it (Qualcomm .99, Silicon Labs and Adobe 1.0), and
  blogs that write a campus drive up themselves share under .1 with the company's.
- **Not only Google:** NVIDIA, Micron and PayPal are read from two lists of their own, Workday's and Eightfold's (in case one refuses
  the app), and Coupang from two Greenhouse boards: 14 of their jobs stood there twice.
- **Now:** 28 listings under 26 cards on a copy of his list; New went from 769 to 756. None of 22 pairs known to be two jobs was put
  together. Four pairs that are, or may be, one job stay apart: Barclays' "Software Engineer AI" (half the text differs), Flight
  Centre and FCM Travel (two names), Fractal's Gen AI data scientist, and two write-ups of Capgemini's Exceller.
- **Tested on jobs that are different by definition:** 26,394 pairs of openings on one company's own list, with one side as a job blog
  would have it, without the company's link and number. 43 pairs looked the same with the company's text and 83 without it. (As
  they are, none does, but only because their numbers differ, which comes before anything else.) A made-up blog page about one of
  1,869 openings went to the right card 3,568 times of 3,738 and stayed alone the other 170 times. About an opening the app
  doesn't have, it landed on one of the same name in up to 90 of 1,869 cases (52 with the text, but a check gives a blog's row the
  company's opening of that title and city before the text is looked at: `closing._twin`). It's still there, under "1 more
  listing", and can be taken out.
- **Known, and left as it is:** two openings on a company's own list with the same title and the same place share one key
  (`dedupe_key`), so only the first is stored (until 1 Jan 2027: #114). That's from before. A row for each would look like a duplicate, and a job whose address
  changed would show twice. How many there are isn't known: none among the 18 of Ericsson's that fit his search, and Cisco's site
  answered with a bot check.
- **Nothing is dropped:** with all 335 open jobs from Google, boards and alerts taken off a copy, one check that found them again stored
  334, 13 of them on another's card. The last is in San Francisco.
- **Three checks in a row** on a copy, in which every site listed the same again: nothing new, and no card changed after the first.
- **A review found two ways a job could still vanish**, which none of the measurements went through: that old rule, and a job that a
  company's second list still has, behind the closed one of its first list. Both are tests now.
- **Google's jobs that link straight to the company** (26 of 226) were never looked up, because a search can't be asked. Their link can.
- **Found on the way:** a job that had expired stayed hidden when its site listed it again (Gartner's Business Analyst, 27 Dec).
- **"Why does some of it work only on localhost?"** Only **Fill application** does, because its window opens on the laptop; the API docs
  and sign-ups are closed through the link on purpose. The README still said so of connecting Gmail, which has worked
  through the link since #2.

## 28 Dec 2026: from a job's link to its form

Kush: some listings link to a third-party page with a link to the true posting, and form filling "bugs out" there; it may not work
either when the link doesn't open the form itself.

- **What was wrong.** The old helper was run on 54 real job pages without filling anything: it reached the form on 11 (Greenhouse, Lever,
  Ashby, one of four Eightfold sites, Oracle's first step). Causes: cookie notices over the Apply button; "Apply" wordings it
  didn't know; it gave up after 15 s, also behind a check that Kush could have answered; and search, newsletter and sign-in boxes
  counted as the form. On freshershunt.in it had typed his email address into the newsletter box, and on freshersbridge.in it
  pressed another job's Apply.
- **Now**, on the same pages without the ones that show a check: 19 forms reached, 6 sign-ins left to him (Google, Synopsys, Siemens,
  HCLTech, Qualcomm, Tata Elxsi), 4 jobs recognised as closed, 3 that lead to iCIMS (its servers couldn't be found that morning).
  The Cisco job on freshershunt.in ends at Cisco's own form. **Not tried in a real window:** Workday, SmartRecruiters, Rippling and
  Himalayas, which answered the headless test browser with a check or "access is temporarily restricted".
- **Where his jobs link to:** of 226 found through Google, 26 to the company or its platform, 105 to a listing that may be read, 78 to
  one whose terms forbid it, 17 to LinkedIn and the like. Google's own lists of places to apply had no better link in five searches.
- **The way to the company** was found on 24 of 73 saved pages, never a wrong one; on eight blogs for freshers, on 20 of 23. Of the 19
  different postings behind them **10 were gone** (two sent on to an error page), 3 open and 6 unclear: Superset asks programs to
  stay out, and Accenture sent on to its job search.
- **One Google web search per job** (six tried) found the posting for two. Not built: it costs a search each.
- **Searches used for this:** 9 on SerpApi and 2 on JSearch, which the app's own counters don't show.
- **Terms read that day.** They forbid automated tools or scraping: shine.com ("deep-link, page-scrape, robot, spider"), iitjobs.com,
  xyntara.in, joblaggayi.in, hiredoor.in, goodprofile.in, gravityer.com, olibr.com, jobs.aanasolutions.net, joinsaarthi.com, wantjob.in,
  mailermen.com, nexisgrow.com. Nothing against it: freshershunt.in, freshersdunia.in, freshersbridge.in, talentd.in, yohire.in,
  careergemfreshers.org, fresheroffcampus.com, myinternships.in, thejobcompany.co.in (its robots.txt closes /apply/), careersat.tech
  (within its robots.txt). No terms found: jobinsider.in, techible.io, tradermath.org. robots.txt says no: offcampusjobs4u.com, jobrapido,
  jobaaj.com, classicjobs.in, most of bebee.com. Bot check: jobleads.com, jooble.org, simplyhired.co.in.
- **Left to Kush:** whether a check may read the listings on those blogs by itself, so that dead jobs go without his opening them.
  (He said yes the same day: see above.)

## 27 Dec 2026: how Claude Code is set up here

Kush asked to learn harness engineering and to have it applied to his Claude Code. What was tried and measured, with Claude
Code 2.1.356, so that nobody has to guess again:

- **Notes.** `CLAUDE.md` had grown to 374 lines, 14,300 tokens by `claude -p "/context"`, read at every step.
- **When rules load.** A rule with `paths` loads after Read, and after `cat` or `grep` on its own. Not after `cd ... &&`, in
  a pipe, from a script or with the Grep tool, and nothing at all loads from a session's scratchpad, where 65 worktrees had
  been made by hand. Hence `.claude/worktrees/`, and the reminder in `guard.mjs`.
- **What the deny rules stop** (tried on a dummy file): `cat`, also after `cd` and in a pipe, `>>`, and `cd x && git clean`. Not
  `node -e`, `git -C . clean` or `grep -r`. `guard.mjs` covers the last two; a script can still open any file.
- **No hook after each edit.** Of 522 calls that had changed files, 358 were shell commands, which a hook on Edit and Write
  never sees. `check.mjs` asks git what changed instead, once, when Claude is about to finish.
- **`worktree.symlinkDirectories` fails here** (EPERM: Windows wants Developer Mode) and says so only in the debug log. So
  `check.mjs` links `node_modules` with a junction. Removing the worktree with git, `rm -rf`, `git clean` or Remove-Item left
  the real files alone (tried on dummy files).
- **`check.mjs --all`** took 76 to 84 s in three runs. `motion.spec.ts` runs last and alone: beside the others it failed in
  one run of two. Types are checked without tsc's build cache, which a worktree would share with the live folder.
- **Said aloud.** In the first version a passed check said nothing, and Claude told Kush that it hadn't been checked. Now
  he's shown "Checked and passed".
- **47 calls lost, 19 to 22 Dec:** the AutoMode plugin put `set -o pipefail;` before piped checks, and auto mode refused them,
  because the command was no longer the one it had reviewed. It didn't happen again on the 27th.
- **Left to Kush:** a session for each task (the long one read 383,000 tokens a step; starting fresh after each merge comes to
  about 225,000), and his auto-compact window, 1,000,000 tokens since 22 Dec (222,000 a step before, 567,000 since).

## 23 to 26 Dec 2026: from more jobs to better ones

How each part works now is in the rules. These are the numbers behind it. From #74 on everything was tested on the laptop only: GitHub's
free minutes ran out on the 23rd.

- **The public link couldn't be turned off** (#70): Tailscale refused the old command, and the script said "off" without looking.
- **Closed jobs that looked open** (#71): Workday says "permission denied" (S22), and Eightfold's older API still has the record. Of 133
  Workday jobs looked up until then, one was ever found gone.
- **India added, and 45 of the best 50 jobs were bare titles** (#72): a title covers all of its few words. A check reads 400 descriptions
  now, and opening a job reads its own. Rippling's came with #75.
- **701 of the 1,719 jobs in New asked for 3 or more years** (#73). Before any was hidden, the reading was tried on all 1,470 stored
  texts: 36 jobs no longer count as asking for that much, and 73 now do.
- **Tailor resume had never been used** (#74): no PDF came out of it, and the AI knew one page. Hence Facts for the AI, a PDF made from the
  text, and `claims.py`.
- **Settings and pages** (#76 to #78): the longest settings page went from 6.1 screens to 1.8, and Sources from 17.2 to 1.5. A job deleted
  from the pipeline goes back to New.
- **Pay** (#79), on 68 jobs with their pay hidden: 32% off from memory, 15 to 18% beside other companies' pay, 6% beside their own.
- **Without Claude** (#80, #81): Qwen judges, 9 points from Claude over 72 jobs. The 36 it was chosen on had said 7. Claude had filed 12 of
  22 placement openings where Discover never sees them, so a rule reads those.
- **The AI wasn't shown what a job asks for** in 29% of the open ones (#82). With the new excerpt its scores are 2.9 points from those for
  the whole text; before, 6.3 (24 jobs).
- **Google's searches** (#83): 16 of 240 free ones had been used by the 26th, and "software engineer in Noida" listed 10 jobs, none for a
  fresher. Now every role in every city, said for freshers, and every second one for the class of 2027.
- **A drive that closed on 9 Dec stood sixth, with 80** (#84): nobody had told the AI the date. The last day to apply is read now. And
  one slow search no longer costs the four after it.
- **Pages that move** (#85): Kush found the website weird without transitions, most of all on a phone.

## Where things stood on 20 Dec 2026

1. **Most Workday sites, and Himalayas, refuse the app** with a Cloudflare bot check, with WARP off too, so it isn't
   the laptop's network. The app skips them (never tries to get past one). In the 20 Dec check, `wd5` and `wd1` refused
   (3 companies each, so each data centre waited 6 hours) and no `wd3` site did. The way in is Workday's own job-alert
   emails: the Gmail sync takes `myworkdayjobs.com` links from them. NVIDIA, Micron, PayPal and Autodesk are also read
   from Eightfold, and Nasdaq from Greenhouse (PR #13).
   **21 Dec:** a full `python -m app.check_sources` run (741 sources, 433 s, no keys spent) read all 66 Workday sites
   with no bot check, so the refusals come and go; the app still never tries to get past one when it happens. That run
   started with no saved waits, so it asked every site (since 23 Dec it keeps to the app's). Results: 671 read, 67 with no
   public feed (the `auto:` startups), 3 failed: AMD and Schneider (see 4 below) and one Workable rate limit.
   - **Since 19 Dec, merged:** Unverified tab and closed-page text (PR #9); screen sizes (#10); JSearch, Google for
     Jobs, optional with `JSEARCH_API_KEY`, capped at 130 automatic and 190 total searches a month in
     `backend/data/jsearch-usage.json` (#11, #15); SerpApi Google Jobs, the free stand-in for Apify, optional with
     `SERPAPI_API_KEY`, 4 checks a day and 240 searches a month in `backend/data/serpapi-usage.json` (#24, live-tested 21 Dec: 10 India jobs from one search, counted as 1); Check on Google, `POST /api/jobs/{id}/google-check` (#14); the
     "No public feed" group, searched on Google in turn (#16); the "More employers" group, 532 Greenhouse, Lever and
     Ashby boards from the CC BY-NC lists of Feashliaa/job-board-aggregator, none ticked by default, in
     `services/catalog_boards.py` (#17, #18); the source registry, Recruitee/Personio/Breezy/Teamtailor/Rippling,
     five remote feeds, Apify (paid, off without `APIFY_TOKEN`; Kush wants free sources only), the YC startups group
     and one-job-many-sources (#21, migration 0006); five fixes from a code review: form filling can't submit through
     Enter or a button, Gmail reads a backlog oldest first, Send can't send twice, expiry uses the last-confirmed
     date, lookups skip resting sites (#22); one blocked-sites list refused by the HTTP client, connections only to
     the checked public address, every website link through `ExternalLink` (#23); SerpApi apply links to LinkedIn and the
     other `NO_FETCH` sites ranked last, and tests blanking every source key so a key in `.env` never reaches one (#25);
     bot-check waits and rate-limit cool-downs saved, so a restart keeps them (#26; in one file for every program since
     #69); a 10 second connect limit and clearer messages (#27).
     Added 21 Dec (PR below): American Express, EXL, Honeywell and Dell on Oracle sites (Dell's own address is the one
     entry in `ORACLE_OWN_HOSTS`), Expedia on Workday, Thoughtworks on Ashby, ten startups from a probe of 241 names, and
     per-site counts of alert emails in Discover → Sources → Job-alert emails (`alert_coverage`).
     Also 21 Dec: a "Tick N new employers" button (companies carry `added`); own-page readers in
     `sources/careers_pages.py` (`site:deshaw`, `site:makemytrip`, `site:mediatek`, `site:tataelxsi`, `googlecareers:india`) and `sources/zohorecruit.py`. A page is read only
     after both its robots.txt and its terms were read: SAP, Nutanix, Apple, Flipkart, Meta and IBM forbid bots in their terms; KPIT's list is behind a reCAPTCHA.
     Sitemaps of
     the no-feed companies were checked on 20 Dec: none gives a usable India location, so no reader was built.
     Telegram and WhatsApp were checked the same day and are in the registry as not read (PR #37): Telegram's content terms
     allow access only as an ordinary user or an API client or bot (and ban scraping for AI), and WhatsApp forbids automated
     access and has no read API; the manual route is Discover → Import a job. Still unread: IBM, SAP, Nutanix, Apple,
     Flipkart, Meta (terms), KPIT (reCAPTCHA), ZS (its job site shows "Application Maintenance" and `noindex`), Zerodha
     (2 legal roles), Info Edge sites. Unused code was removed with vulture and knip (PR #38); the website's own 4 days tags
     an unverified job, so `UNVERIFIED_TAG_DAYS` is gone from the backend.
   **22 Dec vet:** a crawl of all 763 sources returned 60,068 postings; 80 sources returned nothing (67 `auto:` startups
     with no public feed, 9 Workday sites on `wd1`/`wd5`, AMD and Schneider, 2 others). With Kush's saved settings
     (Noida, Gurugram, Delhi; fresher; 45 days) 316 of them pass the filters; with "India" added, 1,909 do. Most of the
     rest are other countries (location), senior titles (level) or older than 45 days (age: about 2,000 Indian jobs).
     Pay: 261 of 308 priced jobs in the 21 Dec backup were AI estimates, 47 stated. The AI is now shown stated pay
     from the same company and similar titles (PR #43; since #79, see "Pay" in `.claude/rules/ai.md`). Adzuna has no keys set, so its
     salary histogram is not used; a free key would add a market anchor.
     A probe of 239 more names on the platforms the app reads found boards for 56, and 8 with India engineering jobs
     (Freecharge, Lendingkart, Unacademy, AbhiBus, Continental, JFrog, Clearwater Analytics, Vonage); they are added
     (785 employers). Relevant Indian jobs lost only to the 45-day age limit: 769 (321 of them 46-90 days old).
   **23 Dec, merged:** the bugs a review of the whole codebase confirmed: one way to store, show and add a job (PR #49), the
     site rules in the HTTP client itself (#50), a check that saves in steps and looks up only visible jobs (#51), and
     Discover paged on the server, settings forms that keep what they save, and late answers dropped (#52). Then the
     restructuring the review proposed, with no behaviour changed except where noted: access checks, the AI rule and
     errors in one place each (#54); the routes' work in services (#55); one row per search source (#56); the longest
     functions split, which uncovered two faults in the free AI backups (#57: good answers thrown away for saying
     "context length", and an endless retry); one way to press a button on the website (#58: Save pressed twice made
     two resumes, and some errors were never shown); a file for each part of a page (#59); and the website's types
     checked against the API, with CI once per commit (#60). Nothing from the review is left to do.
   **23 Dec, later, merged:** Kush asked for less code, no hotfixes and more speed. The workarounds went, with their
     causes fixed (#62); the server (#63, #64) and the website (#65) lost about 1,900 lines and no feature; a check
     reads servers side by side and works out only the descriptions it stores (#66); pages open with few, small calls
     (#67). Each old and new version was compared on recorded sites, made-up data and 80 views of the website. Faults
     found on the way: MakeMyTrip's job texts were never fetched, the AI tools started from another resume when
     resumes loaded late, the composer left out the address of a contact that loaded late, and opening the app while
     the server was away signed you out. Reading Kush's whole list once with the new code (764 sources, no keys,
     nothing stored) took 152 s and 9 s of processor time: 60,256 openings, 695 sources read, no bot check, only AMD
     and Schneider failing. The last whole check with the old code took 421 s, all its steps included.
   - **Kush's search settings** (20 Dec backup): roles software engineer, ML engineer, data scientist, AI engineer,
     embedded software engineer; Noida, Gurugram, Delhi; fresher; minimum score 50. NCR-only locations drop most
     board jobs; suggest, don't change, his settings. Role titles in other words ("SDE 1", "Firmware Engineer") get
     the role bonus through `ROLE_ALIASES` in `services/matching.py`.
2. **Connecting Gmail from the Tailscale address** works (merged, PR #2): `services/gmail.py` `redirect_uris()` adds
   `https://<the .ts.net address>/api/gmail/callback` while the link is on, and the code is exchanged with the
   callback the connect started on (carried in the signed state). Kush added that address to the Google Cloud OAuth
   client on 19 Dec. Form filling stays laptop-only on purpose: its browser window opens on the laptop. It now
   follows an Apply button, "Apply Manually", new tabs and Workday-style wizards (PR #3); it leaves sign-in to Kush
   and never presses Next or Submit. Not yet tried on a live Workday job (Fiserv is the one to try).
3. **The Claude Code login the app uses works again** (signed in 19 Dec; it ends between 13 and 16 Jan 2027, see
   `claude auth status --text`). The app's AI and Kush's own Claude Code share his plan's limits.
4. **AMD and Schneider Electric** (Jibe, `careers.amd.com` and `careers.se.com`) were unreachable on 21 Dec, from the
   laptop and from Kush's phone too: AMD never accepts a connection, Schneider answers 503 after 60 seconds. They're
   retried on every check; nothing in the app is at fault.
   **Arm, Synopsys and Coherent** have readers but weren't among Kush's ticked companies (on 23 Dec Kush ticked all 785). Ask before changing his
   sources. NXP's site sits behind a bot check; Xylem's robots.txt opts out.
5. **"Still open?" on live sites:** in `.claude/rules/job-checks.md`.
6. **Docs outside the repo:** in `CLAUDE.md`.
