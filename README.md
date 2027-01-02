# Job Tracker

A job-search manager with an AI assistant, for jobs in India. It finds openings that fit your resume across company careers sites, job boards and job-alert emails. It also fills application forms for you to review and submit, reads your inbox to keep every application's status current, and drafts the follow-up emails you send. It runs on your own computer, for free, and keeps your data there. What the AI reads (your resume, jobs and job emails) goes to the AI you connect, and a daily backup goes to your OneDrive too, if Windows has one.

## Start here

**You need** a Windows computer with:

- [Python 3.14](https://www.python.org/downloads/latest/python3.14/), the version it's tested with: the 64-bit installer
- [Node.js](https://nodejs.org), the LTS version
- for the AI, now or later: [Claude Code](https://code.claude.com/docs/en/overview), signed in, or a [free key](#free-ai-backups) from Groq or Cloudflare. Without one, jobs are scored by keywords, emails are sorted by rules, and nothing is written for you. Keyword scores are low, so tell **Settings → What to look for** to show matches scoring at least 20.

**Set it up** (once):

1. On GitHub, press **Code → Download ZIP**. Right-click the ZIP, choose **Properties**, tick **Unblock** and press OK, or Windows asks about the app's files whenever it starts. Then unpack it into a folder that OneDrive doesn't sync. (Cloning the repository works too, and needs no unblocking.)
2. Double-click **Install Job Tracker.cmd** in that folder. It takes a few minutes, then opens http://localhost:8000.
3. Create your account. The first one owns this copy of the app. Everybody else runs a copy of their own.

**Tell it about you** (about ten minutes):

1. **Resumes → Add version:** paste the text of your resume. Jobs are matched against it.
2. **Settings → What to look for:** your roles, cities and level, and the lowest pay you'd accept.
3. **Settings → Companies:** whose careers sites to read. 211 are ticked to begin with.
4. **Settings → Your details** and **Saved answers:** what application forms ask for.
5. **Discover → Check now.** The first check takes some minutes. After that it checks every 12 hours by itself, while the computer is on.

**Day to day:**

1. **Discover** lists jobs, the best match first. **Details** says why, and what's missing. Press **Add to pipeline** for the ones you want.
2. On the application's page, press **Fill application**. A browser window goes to the form and fills in what it knows. You check it, do the rest, and press Submit yourself. Then press **Mark applied**.
3. The AI assistant on the same page tailors your resume to the job, writes a cover letter or an answer, and prepares you for the interview.
4. **Pipeline** shows where each application stands, and **Upcoming** your rounds and deadlines. Add a round when you're invited to one.

**When you like it**, add what you want, in any order:

- [Gmail](#connect-gmail) (15 minutes): applications update themselves from your emails, and the jobs in LinkedIn's and Naukri's alert emails land in Discover.
- [Free job-search keys](#job-search-keys-optional-free): jobs that Google and Adzuna list.
- [Your phone](#open-it-from-your-phone-public-or-private-link): the same app there, with notifications and your calendar.

Keys go into `backend\.env`, a text file that the installer makes; its lines say what each is for. After a change there, or an update of the code, double-click **Restart Job Tracker.cmd**. **Start in background.vbs** starts the app when the computer was off (**Start at login** in the `scripts` folder does that by itself), and **Stop Job Tracker.cmd** stops it. If something doesn't work, look at **Settings → Backups and status**, and at the log, `backend\data\logs\api.log`.

The rest of this page is the manual, to look things up in.

## What it does

| Area | Features |
|---|---|
| **Pipeline** | Kanban board (Wishlist → Applied → OA → Interviewing → Offer, plus Closed) with drag and drop, search and role-type filters. A strip on top shows applications in progress, new matches, inbox updates in the last week and your next interview. Applications with no reply for 4 weeks (you choose) are offered as **ghosted**: mark them, or press **Not yet** to be asked again in two weeks. On a phone it lists only the stages that have something in them. |
| **Discover** | Checks every source you've chosen (see [Where jobs come from](#where-jobs-come-from)), drops what doesn't fit (wrong city, senior titles, non-tech roles, old ads), hides jobs that ask for 3 or more years of experience (for an intern, fresher or junior search; a switch in Settings → What to look for shows them, and another hides internships), marks jobs that are for people graduating in other years than you (the year in Settings → Your details) and keeps their score low, as it does for jobs that state less pay than you'd accept, scores the rest against your resume and asks the AI to rank the best few with reasons and gaps. Save, dismiss, or add a posting to your pipeline in one click. The list opens 50 jobs at a time; its search, sorting and counts cover all of them, and two sliders set the lowest score and the lowest pay it shows. Checks run in the background, so you can keep using the app, with live progress, and automatically every 12 hours. A **Sources** tab shows how each source did on the last check. A **Rate** tab lets you rate jobs Good / Maybe / No, shows how well each way of ranking matches your ratings, and lets you choose the ranking (see [Ranking](#ranking)). |
| **Inbox** | Connect Gmail (personal and college accounts). Only job-related emails are read. Each one is classified: application received, assessment, interview, offer, rejection, recruiter or job alert. Your pipeline updates on its own: a new application, a status moved forward, a round added with its date. Job-alert emails feed Discover. The page opens with the updates about you; job alerts are a list of their own. Fix any wrong link in one click. |
| **Outreach** | Suggestions for follow-ups (10+ quiet days) and thank-you notes (after an interview). The AI writes a first draft from your application and resume. You edit it and press Send (from your own Gmail, in the original thread for replies). Contacts are recruiters who emailed you plus people you add. |
| **Form filling** | On an application, **Fill application** opens the job in a browser window, finds the way to its form (also from a page that only lists the job), and fills in your profile, saved answers, resume PDF and cover letter. It says when a step is yours: a sign-in, the password of a new account, a check whether you're a person, or a form that might not be the company's. Long answers, such as "Why do you want to work here?", are written by the AI from your resume and your facts, for you to read right there. What's left for you is outlined in orange. **You review it and click Submit yourself.** |
| **Application page** | Details, rounds (OA, DSA, system design, behavioral…) with outcomes, questions and "struggled with" topics, linked emails, a timeline of every change, and the AI assistant. |
| **AI assistant** | Tailor a resume to the JD (saved as a child version with its own PDF, with match score before/after, keywords, gaps and placeholders), cover letter, screening answers, and an interview prep sheet weighted by your past weak spots. It works from the resume and from **Settings → Facts for the AI** (projects, skills and results that aren't on the resume, and what to leave out), and it points out any number or name in a tailored resume that's in neither. |
| **Resumes** | Every version's LaTeX or text, AI review (score, issues by severity, bullet rewrites, ATS notes), and a PDF per version. A version with plain text always has one: a one-page, single-column PDF made from the text when you download it or fill in a form, by the browser that fills in forms, so there's nothing to install and it never lags behind the text. You can attach your own instead; LaTeX is compiled if a TeX engine is installed. |
| **Upcoming / Analytics** | Overdue items and the next 14 days, each one a tap away from Google Calendar. Funnel, clear rate per round type, most-struggled topics, and shortlist rate by resume version, role type and source. |
| **Settings** | A menu of short pages. Finding jobs: what to look for (roles, places, level, what to leave out), companies, job boards and alerts. Applying: your details for forms, facts for the AI, saved answers. This app: Gmail, phone and calendar, backups and status, look and account. A page tells you when something on it isn't saved yet, and asks before you leave it that way. |
| **On your phone** | Install it like an app (home-screen icon, full screen, a clear page when the laptop can't be reached). Notifications for new strong matches, a morning summary of the day's interviews, deadlines and follow-ups, and an alert when something stops working (Gmail needs reconnecting, a backup fails, the AI or a job check fails). Subscribe your calendar to your rounds, deadlines and follow-ups. See [On your phone](#on-your-phone). |

### Ground rules the app enforces

- **It never submits an application.** Form filling stops at a filled form in a window you control. It doesn't solve CAPTCHAs and doesn't automate LinkedIn, Naukri, Indeed or Glassdoor. On other job boards whose terms forbid automated tools, it opens the page and leaves the pressing to you.
- **It reads careers sites politely.** Before reading a careers website (Workday, Eightfold, Oracle and other company careers sites, amazon.jobs, Workable, RSS feeds, imported links) it checks that site's `robots.txt` and leaves alone anything the site asks automated tools not to read; those show as **Opted out**, with a link so you can set up the site's own job alerts. It spaces out requests to each site and honours `Crawl-delay`; different sites are read side by side, so a slow or busy one doesn't hold up the rest. When a site says it's getting too many requests, the app waits as long as the site asks and tries once more, then leaves it alone for at least 10 minutes. Requests that were already in line for that site wait too, or aren't sent. A site that answers with a bot check (Cloudflare's "Just a moment..." page and the like) is skipped for six hours. On Workday's servers it doesn't count against the other companies until three in a row have answered with one; then that whole group waits. The app never tries to get past one. These waits are kept in `backend/data/site-waits.json`, so a restart keeps to them, and so does every program that reads sites (`check_sources` below). These rules are built into the part of the app that makes the requests, so they hold for every source. The job APIs that Greenhouse, Lever, Ashby, SmartRecruiters, Adzuna, Jooble, JSearch, SerpApi, Apify, Himalayas and Hacker News publish for programs are used as their documentation describes, and feeds that ask for a credit (Himalayas, Remote OK, Jobicy, We Work Remotely, Arbeitnow) get one next to their jobs, with links to their listings.
- **It never guesses about you.** What goes into a form (address, notice period, CTC, work authorisation, relocation) comes only from your saved details and answers. Gender and date of birth go only into a form that insists on them. So does what else a form asks about you as a person, such as ethnicity, disability or marital status, and only with an answer you saved for that very question. What the AI writes into a form has to stand on your resume or your facts, and is marked there, so that you read it before you submit. Passwords, ID numbers, codes that a site sends you and boxes that accept terms are always left to you.
- **It never emails anyone on its own.** Every email is a draft until you press Send and confirm, and pressing Send twice still sends it once. It only writes to people you added or who emailed you, and at most `OUTREACH_DAILY_LIMIT` (20) a day.
- **The AI only uses what's in your resume.** It may reword, reorder and choose emphasis. It never invents skills, projects or numbers; where a number would help, it writes a placeholder like `[X%]`. Requirements you don't meet come back as gaps. These are instructions to the model, not guarantees, so read what it writes before you use it.

## Where jobs come from

| Source | How it's read |
|---|---|
| **Company careers sites** | A built-in list of 838 employers with engineering, data and embedded teams in India (big tech, semiconductors and EDA, embedded/automotive, Indian product companies, fintech, global SaaS, AI, quant, Y Combinator startups). 789 are read automatically through the public job-listing APIs of their hiring platforms: **Workday, Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Recruitee, Personio, Breezy HR, Teamtailor, Rippling**, **Eightfold** (Microsoft, NVIDIA, Qualcomm, Micron, Infineon, STMicroelectronics, Ericsson, Eaton, PayPal, Autodesk, Morgan Stanley, NetApp, Lam Research, HSBC, Amdocs), **Oracle careers sites** (Oracle, Texas Instruments, JPMorgan Chase, American Express, Dell, Honeywell, EXL, onsemi, Coherent, Nokia, Emerson, BNY, Akamai), AMD's and Schneider Electric's careers sites, Zoho Recruit sites (Zoho's own feed), Google Careers (page one of a search for each of your roles: its robots.txt keeps tools off later pages), D. E. Shaw India's, MakeMyTrip's, MediaTek's and Tata Elxsi's careers pages, Arm's and Synopsys' careers sites (read from their sitemaps), and amazon.jobs. Board names were checked against each platform in November and December 2026; companies whose platform couldn't be confirmed are looked up on the first check, and if no public feed turns up they show as **No public feed** with a link to their careers page (not as a failure), and Google is asked about them instead, in turn (see [Job-search keys](#job-search-keys-optional-free)). Results are filtered to India (or your cities) on the platform's side where it allows. The other 49 (Apple, Meta, Intuit, Palo Alto Networks, NXP, Sandisk, HARMAN, Thales, Xylem…) run portals that can't be read automatically, or ask automated tools to stay away. The app links to each one so you can set up its job alerts. Tick or untick companies in **Settings → Companies**. **Discover → Sources → Job-alert emails** shows, for each job site that forbids automated reading (LinkedIn, Naukri, Indeed and the rest), how many alert emails Gmail sync has read from it and when the last one came, so you can see which alerts still need switching on. The group **More employers** (531 of the 838, on Greenhouse, Lever and Ashby, none ticked) comes from public board lists: each board was read once and kept if it lists at least one engineering, data or similar job in India. Tick the whole group with **All**, or just the ones you want. The group **Y Combinator startups** (39, none ticked) lists YC companies hiring in India, read from their own boards: YC's own job site forbids scraping. |
| **Your own careers links** | Paste any careers page or job link (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable, Recruitee, Personio, Breezy HR, Teamtailor, Rippling, Eightfold, Oracle careers sites, Amazon), or just a company name, and the app works out the platform. **Check** tries it right away and shows how many openings it lists in India. |
| **Job search APIs** | **Adzuna** (India), with a free key for a personal job search; **Jooble** (India), with a key whose form asks for your phone number; **JSearch** and **SerpApi** (both Google for Jobs), each with a free key; **Apify**'s careers-site job database with a paid token (see [Job-search keys](#job-search-keys-optional-free)); the monthly **Hacker News "Who is hiring?"** thread, filtered to India and remote-friendly posts. |
| **Remote-job feeds** | When you allow remote roles: **Himalayas**, **Remote OK**, **Jobicy**, **We Work Remotely** and **Arbeitnow**, keeping only jobs open to people in India, Asia or anywhere. |
| **RSS / Atom feeds** | Any job feed you add. |
| **Job-alert emails** | LinkedIn, Naukri, Indeed and Glassdoor don't allow automated reading, but their alert emails do the same job. So do Internshala, Unstop, Instahyre, Cutshort, Wellfound, foundit, hirist, iimjobs, Peerlist, apna, Shine, TimesJobs, Amazon, Google and Microsoft Careers, and any Workday company. Turn alerts on for your roles and cities; with Gmail connected, every job in them lands in Discover, read by the AI or, without it, straight from the email's links. Openings your placement cell sends through Superset land there too, with the email as their description. |
| **Import** | Paste a link or a job description on Discover (the text, for a site whose terms forbid automated reading). A job you already have isn't stored twice: it goes back to New, with its description and stated pay filled in if they were missing. |

Discover → **Sources** opens with the last check in numbers and the sites it couldn't read, by what went wrong. Everything else opens a part at a time.

**Every source** there lists every place jobs could come from, including the ones the app doesn't read and why (LinkedIn's terms, a site's robots.txt, no public feed), with each one's status, jobs found, last success, error rate and cost. [docs/source-coverage.md](docs/source-coverage.md) is the full report, with what a live test showed.

**One job, many sources:** a job is stored once, matched by its link or by company, title and place; the other sources that list it are noted on it, and a job put up again after it closed is linked to the earlier posting. On a company's own list every link is an opening of its own, also when several have the same title in the same place, and it stays for as long as its own link is there. A link from a job blog or from Google can look different from the one on that list, so there the job's number in it counts, too.

**One row for one job:** Google often finds the same opening on a job blog, a job board and the company's own site, each with a title of its own, and a few companies have two lists of their own. They're one row in Discover: the company's own listing if there is one, else the one that says most, with "2 more listings" beside it. Details links to each, and what the row lacks, such as a description, comes from the listing that has it. One ad that a company has put up several times, word for word the same, is one row, too. The company, the title and the place decide whether two listings are one job, and the text can speak against it. A title's numbers, its level, and software or hardware count, so an Associate Engineer never disappears behind an Engineer. When it isn't sure, you see a job twice rather than miss one. Nothing is deleted: **Not the same job** gives a listing its own row again, for good. A job you've dismissed keeps away what's found of it later, but takes nothing with it that you left beside it.

**One text for many companies:** some sites make a page for each company from one template, with only the names changed. When a site shows the same text for three companies or more that have nothing to do with each other, those listings get the tag **Same text for 7 companies**. There may be no opening behind them, so they score 35 at most, which is below the usual minimum score, and get no AI review. Look on the company's own site instead.

**Matching:** postings are filtered by your cities (Delhi, Noida and Gurugram count as one NCR area), or kept from all of India when you also list "India" in Locations: a job in one of your cities then keeps its score, a job in another Indian city scores 10 points lower and shows an **Outside your cities** tag (jobs with no city, or remote, are left alone), and Adzuna and Jooble ask country-wide instead of by city. The lower score applies when the list is shown, so it covers jobs the AI already reviewed, and a lower **Show matches scoring at least** brings them back. With **Remote** off, an office in an Indian city that also allows remote ("Bengaluru, India, Remote") is still kept; "India (Remote)" counts as remote. Level (intern/fresher skips senior, lead, manager and "II/2" titles) and title keywords filter too. They're scored by how much of the JD your resume covers (or by the ranking you choose, see [Ranking](#ranking)), then the AI reviews some at each check (**Jobs the AI reviews at each check** in Settings).

**Old postings.** A job stays on your list for as long as the company's own site has it, however long ago it was posted, and leaves once the checks find it gone there. **Hide jobs older than** (45 days to start with) is for ads on job boards and blogs, which often outlive the job. An ad that names the year in Settings → Your details ("2027 Campus Hire", "2026 and 2027 batches") is never too old either: companies open their programmes for next summer's graduates in September. Every second search on Google asks for such jobs.

**Deadlines.** A job that names the last day to apply ("Apply before December 9, 2026") shows it on Discover. Add the job to your pipeline and the day goes with it, so Upcoming, your calendar and the morning summary remind you. Once the day has passed, the job scores 35 at most and gets no AI review. A company that still lists a job after that day has given more time, so there it no longer counts; job boards leave old ones up.

**Two lowest pays.** Settings → What to look for has two, in lakhs a year, with 0 for any. A job that states less than the **Lowest pay you'd accept** (6 to start with) scores 10 at most and gets no AI review. Only certain pay counts: what the posting states or what you typed. An estimate never lowers a score, whoever made it, nor does a pay the posting itself calls estimated or a figure that only a job site adds, and an internship's stipend isn't compared with a year's pay. The other, **Min pay slider starts at** (any to start with), lowers no score: it's about what Discover shows, and goes by estimates too (see **Pay** below).

**Which jobs the AI reviews first.** It looks at every new title, company and place, 110 at a time, and guesses how well each job would fit. The reviews then take turns between the titles it liked best and the best keyword matches, because each finds good jobs the other misses. That first look only decides the order; the scores you see are the keywords' until a job has its review. Change your resume, roles, places or level, and every second review goes to a job you already have, best score first, until those that could reach your minimum have been judged again for what you're looking for now. The AI reads your newest resume first.

**Descriptions.** Many sites (Workday, Oracle, Eightfold, SmartRecruiters) list jobs without describing them, and each description is a request of its own. A check reads up to 400, at most 12 from one site, starting with the ones whose titles look best; the checks that follow fill in the rest. Open a job that still lacks its description and the app reads it from the job's own site then and there, or says that the site no longer has the job. The AI reviews such a job once its description is in: from a title it can only guess.

**Closed jobs:** every check also notices jobs a company has taken down, and closes one only when separate signals agree: missing from the company's complete listing twice and its own page or API saying it's gone (Greenhouse, Lever, Arm, Synopsys), missing three times (Ashby, Workable, Recruitee, Personio, Breezy HR, Teamtailor, Rippling, Zoho, and careers pages with a reader of their own, such as D. E. Shaw's), or, on sites the app searches (Workday, Oracle, Eightfold, SmartRecruiters), missing twice and then "not found" from the job's own lookup on two different days. Himalayas jobs, jobs you imported from a link and jobs that Google lists by the company's own page are looked up on their own the same way. Jobs from LinkedIn and other alert emails, and ones found on somebody else's page, follow the same job on the company's own careers site: the app looks for it among what that site listed, then asks the site's own search for the title (Workday, Eightfold and Oracle sites). A site that couldn't be read doesn't leave its jobs unchecked: one unseen for three days is looked up on its own. A site that is refusing the app for now (a bot check, or a cool-down after "too many requests") isn't asked: its jobs wait until it takes requests again, and their turn goes to sites that can answer. A site that gave no clear answer at all is asked about one job a check until it does, and only jobs your settings show are looked up. Those waits are saved as they start, so restarting the app doesn't make it ask a site again that has just refused it. A site that suddenly lists less than half as many jobs as last time, or a check that would close over half of one site's jobs, closes nothing, and a job a check closed is looked up once more two days later in case its site erred. Closed jobs move to Discover → **Closed**; **Mark as closed** / **Mark as open** in a job's details sets it yourself, and a job you call open stays open. **Still open?** in a job's details asks its site right now. The Sources tab counts what each check's lookups answered (open, gone, unclear).

### Ranking

Discover → **Rate** shows one job at a time; rate it **Good**, **Maybe** or **No** (keys 1, 2, 3; S skips). Jobs come from high, middle and low scores in turn, so your ratings cover the whole range. With 10 or more ratings the tab shows, for each way of ranking, the share of Good jobs among its top 10, NDCG@10 and AUC, beside what picking at random would get. You choose how jobs without an AI review are ranked:

- **Keywords** (the default): how much of the posting's vocabulary your resume covers, plus role, city and level. A role also matches its usual other names: "software engineer" matches "SDE 1" and "Software Developer", "embedded software engineer" matches "Firmware Engineer" (the list is `ROLE_ALIASES` in `services/matching.py`). How rare a word is, is judged among all your jobs, and a job that says little (only its title, say) can't score high for it.
- **Keywords + meaning**: adds how close the posting's meaning is to your resume, from a small embedding model (potion-base-8M, about 30 MB, downloaded once from Hugging Face into `backend\data\models` when you press **Get the meaning model**). It runs on the laptop; no text leaves it.
- **Learned from you**: a logistic regression trained on your ratings and on what you save, add and dismiss (at half weight), once it has 8 good and 8 not-good examples. It's measured by cross-validation, so it's never graded on the ratings it learned from.

**Compare providers** scores six of your rated jobs with Claude Code and each free backup, and shows how far apart they land (average gap, rank agreement) and how each matches your ratings.

**Pay:** each posting shows a pay range with where it came from. In order of trust:

- **From the posting** (green): pay the employer states, read from the salary fields of its own hiring platform (Lever, Ashby, Recruitee) or its page on Himalayas, or from the description ("CTC 18-24 LPA", "₹50,000/month", "6-10 Lacs P.A.", "$120K–$160K"). Bonuses, equity grants, insurance cover, funding and company figures aren't mistaken for pay. For a job that can be in India and elsewhere, what the ad pays abroad doesn't count ("$150,000 if located in New York"): if it doesn't name the pay in India too, you get an estimate.
- **What you know** (green): under a job's **Details**, press **I know the pay** and type it: "18-22 LPA", "40,000 a month", or just "18-22" (lakhs a year). It stays until you remove it, and the company's other jobs are estimated from it.
- **A site that lists the job** (green): when the posting itself states no pay, but a job site does, in its salary field or in a listing of its own. **Details** says which site. It can have guessed it, so it lowers no score, and the company's own figure or yours takes its place. If the posting's text names about the same pay, the figure counts as the posting's.
- **Adzuna estimate** (low confidence): Adzuna's own prediction when the ad states none.
- **AI estimate** (≈, low or medium confidence, never high): when nothing is stated, the AI estimates it next to real pay. Every check keeps what engineering jobs in India say they pay in rupees, also the ones that don't fit your search, for a year. Each job is priced beside the eight most like it: the same company's first, then by title and level (`services/pay_estimates.py`). Only real figures count, never another estimate. On 68 jobs whose stated pay was hidden from it, the estimate was typically 6% off when the company's own pay was among them (medium confidence) and 15 to 18% off when it wasn't (low); from memory alone it was 32% off. An answer far from what real jobs at that level pay isn't shown. A check estimates up to 36 jobs: ones you saved, and ones on New that reach your minimum score. Jobs without any pay come first, because a notification may name them next. After that, an estimate is made again once the company's own pay is known. For any other job, press **Estimate pay**. Stated pay always replaces an estimate.

<a id="your-campuss-pay"></a>**Your campus's pay.** The companies that pay best hardly ever say so in a posting. If you have a list of what companies paid the graduates they hired at your campus, save it as `campus-pay.csv` in `backend/data/users/<your account's number>/` (1 for the first account), a company a line:

```
company,also,years,offers,low,middle,high
Acme,Acme Labs|Acme Semiconductor India,2022-23,44,19,24,31
```

Pay is in lakhs a year, low and high hold the middle half of the offers, and `also` has the other names the company's jobs come under, with `|` between them. The estimate for a job for somebody who starts out is then made next to what that very company paid, and says so under **Details**. It says nothing about other companies' jobs, internships or jobs that ask for more than two years, and like every estimate it's never certain, so it lowers no score. On 1 January 2027, 51 estimates were made again with such a list: for entry-level jobs they had been typically a third below what the same companies paid on campus. Afterwards they were about 15% below. How right that is can't be measured, because hardly any of these companies states what it pays a fresher. Leave out companies with only an offer or two: that would be somebody's own pay.

Glassdoor, LinkedIn and AmbitionBox salary data isn't used: none of them offers a public API, and their terms forbid automated collection. Sort by **Highest pay first** to compare (different currencies and monthly stipends are converted roughly to a yearly figure). The **Min pay** slider on New leaves out jobs that pay less, by the top of their range, stated or estimated. Under the list it says how many it left out, and how many of those only by an estimate. Jobs whose pay isn't known stay, and so do internships. It opens where **Min pay slider starts at** in Settings says, and what it leaves out then isn't counted in the menu or on the Board either, nor named in a notification. Moving it only changes what you're looking at.

**Check the sources live** (from `backend`, with your venv):

```powershell
.venv\Scripts\python -m app.check_sources                    # every company with an automatic source
.venv\Scripts\python -m app.check_sources --company adobe microsoft samsung
.venv\Scripts\python -m app.check_sources --source https://jobs.lever.co/cred razorpay --boards
```

It prints, per source, whether it responded, how many openings it lists and how many are in India (`skip` means the site opted out through robots.txt, or the company has no public feed). Companies move platforms now and then: if one fails, open its careers site, copy a job link, and add it under **Other careers sites**.

**Many Workday companies "answered with a bot check"?** Since early December Workday's servers, which sit behind Cloudflare, do that on some days and hardly at all on others: 57 of 67 companies on 28 December, 0 to 14 on a good day. It happened with WARP off too, so it isn't your network. The app never tries to get past a check: it skips that company for 6 hours, and once 3 companies on one Workday data centre refuse in a row it skips the whole data centre for 6 hours. A normal answer resets the count. Jobs from earlier checks stay in Discover; they move to **Unverified** once nothing has confirmed them for 10 days.

**Use job alerts for Workday companies.** Set up each company's own job alert on its careers page (search your roles and cities, then "Create job alert"), connect Gmail, and turn on alerts in Settings. The Gmail sync already reads Workday job links from those emails.

## Running it by hand, and what's where

**Install Job Tracker.cmd** does this for you. By hand, in PowerShell:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt -c constraints.txt
.venv\Scripts\python -m app.rotate_secrets --first-time    # makes .env from .env.example, with a JWT_SECRET of its own
.venv\Scripts\python -m app.webui                          # installs the website's packages and builds it
.venv\Scripts\python -m app.check_ai                       # optional: a small real request to each AI model
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

The app runs on Python 3.14 and its checks test that; anything older than 3.12 can't read the code. The website needs Node 20.19+ or 22.12+. `requirements.txt` lists the packages the app needs, `requirements-dev.txt` adds what the tests need, and `constraints.txt` pins the exact version of each, so a rebuild gets what's known to work. These commands call the venv's Python directly, so PowerShell's script execution policy doesn't matter. To work on the website with live reload, run `npm run dev` in `frontend` and open http://localhost:5173 instead. On macOS and Linux it's `.venv/bin/python`; the scripts to double-click are for Windows.

**The scripts.** Next to this file are the ones for every day: **Start in background.vbs** (no window opens; give it a few seconds), **Stop Job Tracker.cmd** and **Restart Job Tracker.cmd**. The ones for now and then are in the `scripts` folder: start at login, the phone links, job alerts, a forgotten password and new secrets. There, **Set up job alerts.cmd** walks you through the job boards and careers sites that reach you only by alert email: it opens each one's page in your browser, one at a time, and says what to switch on there (it never signs in or clicks for you); press Enter to open a page, then `d` when you've set the alert, `s` to skip, `q` to stop, and it remembers what you finished (`--all` goes through every site again).

**Your account.** The first one is the **owner**: Claude Code AI, form filling and LaTeX compiling work for it (see below). Forgot its email or password? Double-click **Reset password** in the `scripts` folder: it shows the account's email and lets you choose a new password (it works only on the computer the app runs on).

**Your data** is in `backend\jobtracker.db` (with no `DATABASE_URL`); uploaded PDFs and the form-filling browser profile are in `backend\data`. An update keeps it: **Restart Job Tracker.cmd** installs new packages, rebuilds the website if its files changed (about a minute), and applies new database migrations (`backend\app\migrations`, with Alembic), after saving a checked copy of the database in `backend\data\backups\jobtracker-before-upgrade-<date>.db`.

**Backups.** Once a day (while the app runs) a copy of the database goes to `backend\data\backups\jobtracker-auto-<date>.db`; the newest 7 are kept (`BACKUP_HOURS`, `BACKUP_KEEP`). Each copy is opened and checked as soon as it's made (SQLite's integrity check, every table present, no fewer applications than the database), and a copy that fails is deleted and reported as an alert. The newest copy also goes to a **Job Tracker backups** folder in your OneDrive folder, so one copy lives off the laptop (`BACKUP_MIRROR_DIR`: a different folder, or empty for none). Settings → Backups and status shows the newest copy. `.venv\Scripts\python -m app.backup --verify` checks every copy. Copies you make yourself are never deleted. To restore one: stop the app, delete `jobtracker.db-wal` and `jobtracker.db-shm` next to `backend\jobtracker.db` if they're there, copy the backup over `backend\jobtracker.db`, start the app.

**Restore check.** Once a week the app rehearses a restore: it copies the newest daily backup into a temporary folder, brings it up to date with any newer migrations, opens it with the app's own code, loads every page's data as you, and checks that its Gmail sign-ins decrypt with the current key and that OneDrive holds the same copy. It never touches your database or the backups, and it runs in a separate process, so the app's own connections aren't involved. The result is on the Backups card in Settings, and a failure opens an alert (the check is then repeated daily). To run one now, from `backend`: `.venv\Scripts\python -m app.check_restore` (add a backup's file name to check that copy instead).

**The database** runs in SQLite's write-ahead-log mode, so pages keep loading while a check or sync writes. That's why `jobtracker.db-wal` and `jobtracker.db-shm` appear beside it while the app runs; to copy the database, use a backup rather than the live file.

**Moving to another computer:** set the app up there, stop it, and copy over `backend\.env` and a database backup. The repository holds neither, nor your uploaded files.

**Tests:** `.venv\Scripts\python -m pytest` from `backend` (a throwaway database per test; never touches `jobtracker.db`). One of them, `tests/test_docs.py`, compares this README's numbers, defaults and list of files with the code. Set `TEST_DATABASE_URL` to an empty Postgres database (`postgresql+psycopg://user:pass@localhost:5432/jobtracker_test`) to run them on Postgres, including the migrations, and `JT_TEST_BROWSER` to a Chrome/Edge path to include the form-filling browser tests. Lint and types: `.venv\Scripts\python -m ruff check .` and `.venv\Scripts\python -m mypy` (settings in `backend\pyproject.toml`). The website: `npm run lint` (oxlint, then `scripts/check-rules.mjs`, which checks that every link to another site goes through `ExternalLink`, that times from the server are read as UTC, and that errors are shown by the shared hooks in one place) and `npm run build` in `frontend` (the build type-checks first).

**End-to-end tests** run the built website in Chromium against a throwaway server with its own database (`backend\e2e_server.py`): build the website, then in `frontend\e2e` run `npm install`, `npx playwright install chromium`, and `$env:E2E_PYTHON="..\..\backend\.venv\Scripts\python.exe"; npx playwright test` (in PowerShell; from Git Bash give the full Windows path). To skip downloading Chromium, set `PW_CHROME` to an installed Chrome or Edge, such as `C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe`. To test a build that isn't in `frontend\dist` (the running app serves that folder), set `FRONTEND_DIST` to its folder. They sign in and out, add an application, page through Discover, use the Rate tab, save settings, check that every page fits a 360-pixel screen, and that no page breaks its Content-Security-Policy.

**Everything at once:** `node .claude\hooks\check.mjs --all` runs all of the above side by side, except the tests on Postgres, in about two minutes. Claude Code runs the quick part of it by itself each time it finishes a change.

**Continuous integration:** every pull request on GitHub runs all of the above (`.github/workflows/ci.yml`): the backend's lint, types and tests (with Chromium installed, so the form-filling browser tests run too), the tests again on Postgres 17, the website's lint and build, and the end-to-end tests, with the Python packages at the versions in `constraints.txt`. A merge isn't tested a second time when the very same files passed in its pull request; whatever else reaches `main` is (`.github/workflows/main.yml`).

**Upgrading a Python package** on purpose: `.venv\Scripts\python -m pip install -U <package>`, run the tests, then `.venv\Scripts\python -m app.deps --freeze`, which writes the versions installed now into `constraints.txt`. Commit it, and the checks on GitHub test the same versions. A red cross next to a commit on GitHub means one failed; its log says which.

## Connect Gmail

One-time setup in Google Cloud (about 15 minutes). The app asks for two permissions only: **read** (`gmail.readonly`, used with a search that matches job emails) and **send** (`gmail.send`, used only when you press Send).

1. Go to [console.cloud.google.com](https://console.cloud.google.com), create a project (e.g. "Job Tracker"), and enable the **Gmail API** (APIs & Services → Library).
2. Open **Google Auth Platform** and click **Get started**: app name, your email as support contact, audience **External**.
3. **Data Access → Add or remove scopes:** add `https://www.googleapis.com/auth/gmail.readonly` and `https://www.googleapis.com/auth/gmail.send`.
4. **Clients → Create client:** type **Web application**, authorised redirect URI `http://localhost:8000/api/gmail/callback`. To connect from your phone as well, add a second one: your Tailscale address followed by `/api/gmail/callback`, for example `https://laptop.tail1234.ts.net/api/gmail/callback` (Settings → Gmail lists the exact address while the Public or Private link is on). You can add it to an existing client at any time.
5. **Audience → Test users:** add each Gmail address you'll connect. While the app is in **Testing**, only these can connect, and Google ends each connection after 7 days (one click on **Reconnect** in the app starts another week).
6. *Optional, to stop the weekly reconnect:* **Audience → Publish app** (status **In production**). Google asks for an app home page and a privacy-policy link first (**Branding**), on a website you own, such as a free GitHub Pages site, with its domain under **Authorized domains**. An app only you use (fewer than 100 users) doesn't need Google's verification; you click through an "unverified app" screen when connecting.
7. Copy the client ID and secret into `backend/.env` as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (Google shows the secret only once, when the client is created), restart the app, and use **Settings → Gmail → Connect an inbox**. On Google's "Google hasn't verified this app" screen, click **Advanced → Go to Job Tracker (unsafe)** (it's your own app), then allow both permissions. Repeat for each inbox.

The sidebar shows whether Gmail is connected and when it last synced. The first sync looks back 45 days (`GMAIL_INITIAL_DAYS`). Each sync reads up to 100 job emails (60 for **Sync now**), oldest first, and says how many wait for the next one, so a long backlog is read over a few syncs and none is skipped.

### Keeping it connected

- **Publish before connecting, if you publish.** An inbox connected while the app was still in Testing keeps the 7-day limit: reconnect it once after publishing.
- **Keep the backend running.** Inboxes sync every 15 minutes (and job checks run every 12 hours) only while the API runs. To keep that going without the app open, double-click **Start in background.vbs** in the project folder: no window opens, and the log is in `backend\data\logs\api.log`. **Stop Job Tracker.cmd** stops it. To start it whenever you sign in to Windows, double-click **Start at login (on or off).vbs** in the `scripts` folder once (double-click it again to turn that off); it adds or removes a "Job Tracker" shortcut in your Startup folder and nothing else. At login it starts with no window and opens nothing; give it a minute or two before http://localhost:8000 answers. While the laptop is off or asleep nothing syncs; the next sync catches up.
- **When it says "Reconnect needed"** (in the sidebar and Settings): Google stopped the connection, for example after a password change or if you removed the app's access in your Google account. One click on **Reconnect** fixes it.

Notes:

- A college Google Workspace account works only if the college's admin allows third-party apps. If Google says the app is blocked, set up forwarding from the college address to your personal Gmail instead.
- Tokens are stored encrypted. **Disconnect** revokes the app's access at Google and deletes that inbox's synced emails here.

## Open it from your phone (public or private link)

Job Tracker keeps running on your laptop; a free [Tailscale Funnel](https://tailscale.com/kb/1223/funnel) address lets any browser reach it while the laptop is on and the app is running.

1. Install [Tailscale for Windows](https://tailscale.com/download/windows) and sign in (a free personal account).
2. Double-click **Public link (on or off).cmd** in the `scripts` folder. The first time, Tailscale shows a link asking you to allow Funnel: open it and allow it. (If the window says access is denied, right-click the file and choose **Run as administrator**.) The window then shows your address, `https://<this-pc>.<your-tailnet>.ts.net`. It stays on after restarts; double-click the file again to turn it off.
3. Open the address on your phone and sign in with your usual email and password.

Through the link, sign-ups are closed (only the first account, yours, exists; `ALLOW_REGISTRATION=true` opens them), the API docs are hidden, and the app refuses to answer at all if `JWT_SECRET` is still the built-in development value. Everything you use works the same from the phone, AI included, except **Fill application**: it opens a browser window on the laptop, where you sign in, check the form and press Submit, so it starts only there. That works at http://localhost:8000 and at the link's own address, opened on the laptop. (With a VPN, WARP or a browser's own secure DNS, the request may go out to the internet and back. Then the app can't see that it came from the laptop, and asks you to use localhost.) Connecting Gmail from the link works once its address is in your Google client (step 4 above). Anyone who finds the address sees the sign-in page, so keep a strong password.

**Private link instead.** **Private link (on or off).cmd**, also in `scripts`, serves the same address only to devices signed in to your Tailscale account (install Tailscale on the phone and sign in with the same account): nobody on the internet even reaches the sign-in page. It turns the public link off, and Public link (on or off).cmd turns it back on. The catch: Google Calendar's servers can't fetch the calendar feed through a private link, so a Google Calendar subscription only updates while the public link is on (Apple Calendar on a device with Tailscale works either way).

**The WARP fix.** With Cloudflare WARP on, Tailscale reaches its public relays directly through WARP's tunnel, which drops larger packets, so pages through the public link stall. The fix makes Tailscale always go through its own relay servers, which works with WARP on or off: open Notepad as administrator, add the line `TS_DEBUG_ALWAYS_USE_DERP=true` to `C:\ProgramData\Tailscale\tailscaled-env.txt` (create the file if it's missing), save, then restart the Tailscale service (`Restart-Service Tailscale` in PowerShell as administrator, or restart the computer). Delete the line and restart Tailscale to undo.

If the address doesn't open from your phone, run `.venv\Scripts\python -m app.check_public_link` from `backend`: it tests each step (Tailscale, the app, the public address, a request from the internet) and says which one fails. The report is saved to `backend/data/logs/public-link-check.txt`.

### On your phone

On a phone the menu is a bar at the bottom: Pipeline, Discover, Inbox and Upcoming, and **More** for the other pages, the light or dark switch and Log out.

Pages slide and fade as in an app, and Back takes you to where you were: the same tab, search and place in the list. On a device that asks for less movement (on Windows: Settings → Accessibility → Visual effects → **Animation effects** off) things only fade.

Open **Settings → Phone and calendar** on the phone, through the public link:

- **Install the app**: adds Job Tracker to the home screen; it opens full screen. On iPhone: Safari → Share → Add to Home Screen. When the laptop can't be reached, pages show a short explanation and reopen by themselves once it's back, instead of the browser timing out.
- **Notifications**: **Turn on here** on each device that should get them (a test arrives right away). Under **What you're told** choose any of: new strong matches after each automatic check, the best three, each with its pay first and its score last; a morning summary at the hour you pick of the day's interviews and assessments, deadlines today or tomorrow, follow-ups that are due and applications gone quiet (sent only when there's something to say); a daily reminder, at the same hour, until every site in **Set up job alerts.cmd** is done (a job board counts as done once an alert email from it has arrived, and the reminder stops by itself; untick it to stop it sooner); and alerts when something stops working: Gmail needs reconnecting, a backup fails, every AI provider fails, Claude Code fails while the backups answer, or a job check reads nothing (once when it starts, then at most daily until fixed). A match is named once, when an automatic check first puts it on the list Discover opens with. That can be days after another check found it, because the AI reviews only so many at a time. You aren't told of jobs that a check you start yourself or a change of your settings puts there, nor of one that pays less than your **Min pay** slider starts at, also by an estimate. Open alerts also show at the top of Settings and as a red count on Settings; they close by themselves once things work again. Messages are encrypted for your browser, so the push service that carries them (Google's for Chrome, Apple's for Safari) can't read them. The server's signing key is made once and kept in `backend/data/push-key.pem`. On iPhone, notifications work from the installed app only.
- **Calendar**: **Turn on** gives a private link to an `.ics` calendar of your rounds (with a reminder an hour before), deadlines and follow-ups. **Add to Google Calendar** subscribes your Google account; press it on a computer, since Google's phone app can't add a calendar by link (it then shows on your phone too). **iPhone / Mac** subscribes Apple Calendar. Google refreshes subscribed calendars every few hours and only while the laptop is on, so for a round tomorrow use the calendar button next to it on **Upcoming**, which adds it at once. Anyone with the link sees your schedule: **New link** retires the old one.

## Job-search keys (optional, free)

- **Adzuna:** sign up at [developer.adzuna.com](https://developer.adzuna.com) and choose **Personal job search**, which its terms make free with no payment details, then set `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
- **Jooble:** request a key at [in.jooble.org/api/about](https://in.jooble.org/api/about) (keys are per country, so use the India page; the form asks for your phone number), then set `JOOBLE_API_KEY`.
- **JSearch** (Google for Jobs, which lists many Indian company pages): get a key at [openwebninja.com/api/jsearch](https://www.openwebninja.com/api/jsearch), then set `JSEARCH_API_KEY`. Its free plan is 200 searches a month: checks share 130 of them (counted in `backend/data/jsearch-usage.json`) and the rest are kept for Check on Google. Every second automatic search looks for one of the companies the app cannot read (the "No public feed" group in Settings → Companies: Apple, Meta, IBM and so on), or of those whose job board it couldn't find or whose site asks tools to stay away, the next one each time, for another of your roles each month, and keeps only that company's jobs. A month has about 65 such searches. If the app has [your campus's pay](#your-campuss-pay), the companies that paid there what you'd accept come first, the best payer at the top.

- **Apify** (optional, paid): the [Career Site Job Listing API](https://apify.com/fantastic-jobs/career-site-job-listing-api) actor, a database of jobs from companies' own hiring systems, reaches companies the app has no reader for. On Apify's free plan it costs $0.012 a job and $0.01 a run, so it runs once a day and stops at `APIFY_MONTHLY_JOBS` (350) a month, about $4.50, inside Apify's $5 free monthly credit. Get a token at console.apify.com → Settings → API and set `APIFY_TOKEN`. Apify's LinkedIn, Indeed and Glassdoor scrapers aren't used: those sites' terms forbid scraping.

- **SerpApi** (Google Jobs, free): sign up at [serpapi.com](https://serpapi.com), then set `SERPAPI_API_KEY`. Its free plan is 250 searches a month, and checks share 240 of them (counted in `backend/data/serpapi-usage.json`). Google Jobs gathers company careers pages, including Workday sites that turn this app away, so this is the free way to see them. Google often lists several places to apply for one job; the company's own page or its hiring platform is kept first, then a page that names the company and may be read, and a site the app never reads (LinkedIn and the rest) only comes last. It is the replacement for Apify: the key goes in the URL SerpApi asks for, so it is never printed in the app's log or in an error.

Both take turns through the same list of searches: each of your roles in each of your cities and, if you list it, in India, said for your level ("fresher software engineer in Noida"; without the level Google lists senior jobs), and every second one for people who graduate when you do ("2027 batch fresher engineer"). What's left of the month's searches is spread over its remaining days, at most 6 a check on each, so none is lost at the end of the month. A search that isn't answered is passed over; after a second one, that service waits for the next check.

**Many of these jobs are listed on a job blog or a small job board**, not by the company itself. Opening such a job in Discover (or adding it to your pipeline) reads that page once, where its `robots.txt` and terms allow it, and looks for the link to the company's own posting. When it's found, **Open** and form filling go there, checks follow it, and the company's description takes the place of the listing's few lines. If the company's page says the job isn't there any more, the job is marked **Probably gone** at once: of the first 19 found this way, 10 were. Each check also reads up to 10 of these pages by itself, for the jobs you saved and then your best matches, on nine job blogs whose terms were read and don't forbid it. So a job that's gone leaves your list without your opening it, once its site has said so on two days, and the AI spends no review on it.

With a JSearch key, **Check on Google** in a job's details searches Google for Jobs for that one job and shows where it is listed (the employer's own page, LinkedIn and so on). It runs only when you press it, uses one of the same 200 monthly searches, and never closes the job: not being listed on Google is weak evidence.

On Adzuna and Jooble, each check searches at most 3 roles × 2 places (6 searches), well inside their free limits. The first Jooble check may also try up to two other Jooble country sites to find the one your key belongs to; the app then remembers it.

## Form filling

**Fill application** (on an application with a job link) opens the job in a window of **Edge** on Windows (`AUTOFILL_BROWSER_CHANNEL`, or Playwright's Chromium elsewhere: run `.venv\Scripts\python -m playwright install chromium`), finds the way to its application form, and fills it in. The window uses its own browser profile in `backend\data\autofill-browser`, so you sign in to each careers site once and stay signed in.

**The way there.** A job's link rarely opens its form. The helper goes on the way you would: it says no to a cookie notice, presses **Apply** (on Workday then **Apply Manually**), follows into a new tab, and passes over the Apply buttons of other jobs on the page. When the link leads to a page that only lists the job, such as a job blog or a job board, it goes on from there to the company's own posting, and the application's page offers to keep that link instead.

**Whose form it is.** Anybody can make a Google form, or a page with a form on it. When only a listing of the job leads to one, the helper opens it and types nothing. Look whether it's the company's, then press **It's theirs, fill it in** on the application's page. A form that the company's own page leads to, or a link you put on the application yourself, is filled in without asking. In Discover, a job that leads to a Google form or one like it has the tag **Unconfirmed form**.

**What it fills in:**

- your details (name, contact, address, citizenship, links, education, notice period, CTC, yes/no questions)
- matching saved answers, plus screening answers generated for this application. In a list or a choice, only when the form asks the same question
- your resume as a PDF and the latest cover letter: the version chosen for this application, or your newest one when none is

**A question gets only the answer it asks for.** Your details say that you may work in India, so for a job elsewhere, or a question about another country, that's left to you. Your total experience isn't your experience in Java. Your 12th-class marks come only from an answer you saved for the 12th class. When two options could be meant, neither is picked.

That includes custom dropdowns: Workday's buttons that open a list, and boxes where you type to pick an option. Your details go into the application, and into the form that makes you an account for it. Never into a newsletter or search box, a comment, a sign-in, or a job blog's "check my resume".

**Long answers.** Your details can't answer "Why do you want to work here?" or "Describe a project you're proud of". Claude writes such answers from your resume, your facts (**Settings → Facts for the AI**) and the job's description, and nothing else, and they go straight into the form, outlined in blue. That takes up to a minute: each is read a second time, by a request that knows nothing of how it was written, before it goes in. The note at the bottom of the window says when they're coming. **Read them before you submit**, and change what isn't how you'd say it: you have to stand behind every line. The application's page lists them, each with the words on your resume or in your facts that back it. The app checks that those words are really there, and the names and numbers in the answer.

Only what the form insists on is answered: a question marked as optional stays empty.

- What you type yourself is never written over.
- A yes or no, a choice, a number, and an answer that names something your resume and your facts don't have, that's too long for its box, or that the second reader finds fault with, wait on the application's page. Change the answer if you like, then press **Put it in**. It's there again the next time you fill in the form, for that same question only.
- So does a long answer by one of the free backups, for when Claude is at its limit: they stretch a story now and then.
- What nothing backs stays with you, such as a time you failed that you haven't written about. The more your facts say, the more gets answered: what interests you, for example, and a time something went wrong. What they say you don't know is never claimed, and a part headed "never put this in an answer" is told only as far as your resume tells it.
- What only you can say is never sent to the AI: promises ("I confirm that…"), privacy notices, relatives, agreements with an employer, pay, places and hours, and any question that isn't clearly about your work.
- Whether you've worked at the company is read off your resume, without the AI. When neither your resume nor your facts name it, the answer waiting for you is No.

**An employer's rule about AI.** Some don't want AI in your application, or have a policy on it that you agree to on the form (4 of 128 real forms did). The helper looks for that on the form and in the job's description, before it types anything. Then no answer by the AI goes in, no cover letter and no resume that it tailored. The app can't know whether an AI helped with your other resumes: that would count, too. The application's page quotes the rule. When it shows only on a later page of the form, you're told what had gone in by then, so that you can put your own there.

**Your turn.** Some steps are yours, and both the window and the application's page say which one it's waiting for. It goes on by itself once you've taken it:

- **signing in**
- **a new account**: the helper fills in its form, or the part of the application that asks for one. You choose the password, accept the terms, and press the button
- **a form that only a listing leads to**: saying that it's the company's
- a check **whether you're a person** (Workday and SmartRecruiters show one now and then): the helper waits, and never tries to get past it
- a job board or blog **whose terms forbid automated tools** (Shine, Internshala, foundit and the others in `backend/app/blocked_sites.py`): it opens the page, and you press Apply
- a page where **no button is clearly this job's**

It also says when a job isn't open any more, or its site can't be reached. It doesn't open LinkedIn, Naukri, Indeed or Glassdoor at all, because they can restrict the account of somebody who uses such tools.

**Forms in steps** (Workday's My Information → My Experience → Application Questions, and others) are filled one step at a time: while the window is open, the helper fills each new step as you reach it, and fields that appear after a choice (a phone number after the country). It never presses Next or Submit, and never refills a field you cleared. A banner lists what's left on each step, and those fields are outlined in orange. Close the window when you're done, then **Mark applied**.

Form filling runs only for the owner account, on the computer running the backend (`AUTOFILL_ENABLED=false` turns it off).

## AI providers

Set `LLM_PROVIDER` in `backend/.env`.

### `claude_code` (default): your Claude Code login, no API key

Each request runs `claude -p` headless in an empty temp folder. Built-in tools are off (`--tools ""`), and your plugins, hooks, MCP servers and CLAUDE.md files are skipped (`--safe-mode`, `--strict-mcp-config`). The prompt is passed through stdin and a file, never on the command line. If your Claude Code is too old for one of these, the app tells you to run `claude update`. `CLAUDE_CODE_MODEL` picks the model (`sonnet` by default) and `LLM_TIMEOUT_S` (default 300) is the cutoff.

**Personal use only.** Anthropic's terms say a Free/Pro/Max login is for [ordinary, individual use and can't route requests on behalf of other users](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use). So in this mode Claude Code works only for the **owner account** (`OWNER_EMAIL`, or the first account created). Other accounts get AI only from the [free backups](#free-ai-backups), when one is set up; otherwise they can use everything else and see why AI is off.

### `anthropic_api`: an API key, for anyone

Calls the Messages API with `ANTHROPIC_API_KEY` (`ANTHROPIC_MODEL`, default `claude-sonnet-5-6`). AI works for every account.

### Free AI backups

When Claude Code hits a usage limit (or the Anthropic API fails), the app moves on to free backups, in the order `AI_BACKUPS` lists them (`groq,cloudflare` by default), and goes back to Claude Code once its limit resets. A provider that hits its limit rests until then: Claude Code's message says when, and Groq sends a retry time. Cloudflare doesn't say, and its allowance can come back hours after midnight UTC, when it should, so the app asks again after an hour. **Settings → Backups and status** shows which provider answers and which are resting.

| Backup | Free allowance | Key in `backend/.env` |
|---|---|---|
| [Groq](https://console.groq.com/keys) | For each of the two models: 100 requests and 200,000 tokens a day (about 100 job reviews), 7,000 to 8,000 tokens a minute | `GROQ_API_KEY` |
| [Cloudflare Workers AI](https://dash.cloudflare.com/) | 10,000 Neurons a day (about 70 job reviews) | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` |
| [OpenRouter](https://openrouter.ai/settings/keys), only if added to `AI_BACKUPS` | 50 free-model requests a day | `OPENROUTER_API_KEY` |

**As close to Claude as they get.** The backups were tested against Claude's own answers on 24 and 25 December 2026, and each does what it's best at:

- **Judging** (job reviews, titles, pay, sorting emails, and whether a text keeps to your facts): **Qwen 3.8 27B** (`GROQ_JUDGE_MODEL`, `CLOUDFLARE_JUDGE_MODEL`). Over 72 jobs its scores were 9 points from Claude's on average and put the jobs in much the same order (0.85, where 1 is the same). gpt-oss-120b, which did this before, was 14 points away (0.69). Claude scoring a job twice differs by about 4. Of 60 emails it filed 50 as Claude had, and gpt-oss 34 (Claude a second time: 52).
- **Pay.** On its own a free model prices jobs badly (53% off, on jobs whose pay was hidden from it). So it's also shown Claude's earlier estimates of the jobs most like the one it prices, and landed about 13% from Claude's own figure over 30 jobs.
- **Writing:** **gpt-oss-120b** (`GROQ_MODEL`, `CLOUDFLARE_MODEL`). It writes well but likes to add what would suit the job ("risk-focused summaries for business partners"). So a resume, letter, answer, pitch or email from a backup is read again by the judging model against your resume and facts, and what they don't say is taken out (`services/claims.py`). An application's texts list what went, and say so when nobody could check them. A tailored resume's before and after scores come from the judging model too.

**Claude looks again.** The app keeps who reviewed a job. When Claude can answer, jobs a backup scored take turns with new ones, best score first, and Claude makes a backup's pay estimates again too.

**A check waits.** Free plans count tokens by the minute. During a check, when every provider is at a limit and one is back within a minute and a half, the app waits for it instead of giving up, so without Claude a check takes some minutes longer.

**Consistent answers.** Groq and Cloudflare run the same two models at temperature 0, so their answers to the same question closely match. Every provider, Claude included, gets the same prompts, the same JSON schema and the same score bands (what 90, 80, 60 and 40 mean for a job fit or a resume), so a score means the same thing whichever one gave it. An answer that doesn't fit the schema is passed to the next provider rather than saved. OpenRouter is off by default: its free router picks a different model from week to week, and it is told to use only providers that don't train on prompts, which few free ones are.

Neither Groq nor Cloudflare trains on what you send. Google's free Gemini tier and Mistral's free tier are left out because they may read or train on it, and this app sends emails and resumes. Free tiers cap how much one request can hold, so when a backup answers, emails go 3 per request, jobs 2, pay estimates 5 and titles 55.

**Other accounts.** In `claude_code` mode other accounts never reach your Claude Code login; with a backup set up, they get AI from the backups, through your free accounts. After adding keys, restart the app and run `.venv\Scripts\python -m app.check_ai` from `backend`: it sends one small request to each provider's models and says which answered.

### Keeping AI use down

The AI only gets work the rules can't do, and gets it in as few requests as possible:

- **Email.** LinkedIn's account mail (connection requests, sign-in checks, billing, marketing) isn't read at all, and marketing that only matched the search on a word like "offer" is filed by the rules. Job-alert digests whose job links the rules can read (LinkedIn, Naukri, Indeed and others) are read by the rules, and so are your placement cell's openings on Superset. The AI sorts what's left, 8 emails per request.
- **Job matching.** Jobs that ask for more experience than your level (3+ years for an intern, fresher or junior search) aren't sent: Discover hides them, or shows them with a score capped below the minimum if you've turned hiding off. Jobs for people who graduate in other years than you, that state less pay than you'd accept, or whose last day to apply has passed, aren't sent either. The rest go 6 per request, with the resume compacted and each job cut to 3,200 characters: its opening, then the lines that say who it's for, under whatever heading, then what else fits. New titles go 110 per request, and pay estimates 12.
- **Smaller model for extraction.** Job-alert digests the rules can't read and job pages you import use `CLAUDE_CODE_LIGHT_MODEL` (`haiku` by default; `ANTHROPIC_LIGHT_MODEL` with the API). Matching, email sorting and everything you ask for yourself use the main model. If your Claude Code doesn't offer the light model, the main one is used.

**Settings → Backups and status** shows today's AI requests, and the server log has a line per request with its tokens.

## Security

- Passwords: bcrypt, common and repetitive passwords refused, 72-byte limit enforced. Login is rate-limited per IP and per email, with timing-safe checks.
- Sessions: JWTs that can be revoked. **Change password** and **Log out everywhere** invalidate every other session.
- Every route that names a row by its id goes through one check (`access.py`): another account's row gets the same answer as one that doesn't exist. `tests/test_access.py` tries every such route, new ones included, as a second account.
- Rate limits on registration, login, AI, discovery, imports, form filling, LaTeX and sending email.
- Fetching a link you paste: http(s) only, private and local addresses blocked, every redirect re-checked, 2 MB cap. Careers-site hosts are validated before anything is fetched.
- Every request the job sources make connects only to a public internet address, and to the very address that was checked. A site name can't answer a public address to the check and this laptop's address to the connection (DNS rebinding). Proxy and certificate settings from the environment (`HTTP_PROXY`, `SSL_CERT_FILE`) aren't used for these requests: a proxy would connect around the check, and certificates are checked against the bundled list.
- LinkedIn, Naukri, Indeed and Glassdoor, and the other job boards and blogs whose terms forbid automated tools, are listed once, in `backend/app/blocked_sites.py`. The HTTP client every source uses refuses them, and so do imported links, platform detection and still-open lookups, so a new reader can't forget the check. Form filling reads and presses nothing on them. The job blogs that a check may read by itself are named in the same file.
- Form filling types your details only on the company's own site or the hiring platform it uses, going by the name somebody had to register (`cisco.some-blog.com` isn't Cisco's), on a page that one of these leads to, or at the link you gave. Any other form, such as a Google form that a job blog links to, waits until you've said on the application's page that it's the company's. The button is there, not in the window, where a site's own scripts could press it. Adverts in frames are never read or filled. A password is never typed, and never read: the helper only sees whether there's one in the box.
- Form filling starts only on the computer that runs the app. For a request through the link, the app goes by the sender's address that Tailscale writes into it, which a visitor can't choose, and accepts only this computer's own (`on_this_computer` in `backend/app/security.py`).
- Links to other sites on the website go through one `ExternalLink` component (and new tabs through `openExternal`), so only http(s) addresses become clickable. `npm run lint` fails on a raw `<a>` or `window.open` anywhere else.
- Security headers and a strict Content-Security-Policy on the API and on every page (scripts, styles, connections and workers only from the app itself; inline code only by hash), so an injected script can't run and read your sign-in token; request-size limits (5 MB for PDF uploads).
- Secrets can be replaced at any time: **Rotate secrets.cmd** in the `scripts` folder makes a new `JWT_SECRET` (everyone signs in again) and `TOKEN_ENCRYPTION_KEY` (the Gmail tokens are re-encrypted, so Gmail stays connected), and takes a new Google client secret you paste, without showing any of them. The database is copied first.
- Gmail tokens encrypted at rest; OAuth `state` is signed and expires in 10 minutes.
- **Delete account** removes everything, including uploaded files.

For a deployment other people use: set `JWT_SECRET`, `DOCS_ENABLED=false`, `ALLOW_REGISTRATION=true`, `LLM_PROVIDER=anthropic_api`, serve over HTTPS, and keep form filling off.

## Project layout

FastAPI, SQLAlchemy 2 and SQLite or Postgres; React 19, TypeScript and Vite; Claude through Claude Code or the Anthropic API; the Gmail API; Playwright.

```
Install Job Tracker    what you double-click the first time
Start in background, Stop and Restart Job Tracker: what you double-click day to day
scripts/               the ones for now and then: start at login, public and private link, job alerts, reset password, rotate secrets
CLAUDE.md              notes for Claude Code: ground rules, commands, how a change is made
.claude/rules/         what it needs to know about one part: the server, job checks, form filling, the AI, the website
.claude/hooks/         what runs by itself in Claude Code: guard.mjs before a shell command, check.mjs before it finishes
.claude/settings.json  switches those on, and keeps Claude Code from reading or editing .env files
docs/project-log.md    what was done and found, by date
backend/log.json       how the app's log is written: each line with its time
backend/app/
  main.py              app setup, security headers, size limits, scheduler
  config.py            settings (see .env.example)
  user_settings.py     your details, saved answers and job-search choices: their shape and defaults
  db.py / schemas.py   the database connection, and what the routes take and give
  textutil.py          HTML to text, and names and titles made comparable
  reset_password.py    Reset password.cmd
  models.py            users, applications, rounds, resumes, AI outputs, settings, Gmail, emails, postings, contacts
  migrate.py           applies database migrations on start (Alembic), after a copy
  migrations/          Alembic environment and versions/0001_baseline.py, 0002…, one file per schema change
  security.py / ratelimit.py / crypto.py
  access.py            what a route asks for (the database, you, the AI your data may go to) and "is this row yours?"
  owner.py             the owner's account, and what only it may use
  errors.py            reasons a request can't be done; services raise them, main.py turns them into answers
  clock.py             the time as the database keeps it (UTC)
  llm.py               the AI: one `ask` that tries the main provider, then the free backups
  prompts.py / ai_models.py  what it's asked, and the shape of each answer (which also makes the schema it's sent)
  pipeline.py          new applications and status rules, shared by the API and email sync
  scheduler.py         Gmail sync every 15 min, discovery every 12 h, daily backup, morning summary, alerts
  backup.py            daily database copies, each checked (newest 7 kept), newest mirrored to OneDrive
  deps.py              installs new Python packages, at the pinned versions, on the first start after an update
  commands.py          the options of what you can run yourself (python -m app....): one it doesn't know ends it before it starts
  webui.py             serves the website; builds it, and installs its packages, when either changed
  check_restore.py     the weekly restore check: a copy of the newest backup opened with the app
  rotate_secrets.py    Rotate secrets.cmd: new JWT secret and token key, Gmail tokens re-encrypted
  alert_setup.py       Set up job alerts.cmd: opens each alert-only site's page and lists the steps
  check_ai.py          python -m app.check_ai
  check_sources.py     python -m app.check_sources
  check_public_link.py python -m app.check_public_link: tests the public link step by step
  public_link.py       the link's address and whether it's public (Funnel) or private (Serve)
  blocked_sites.py     the sites the app never reads (LinkedIn, Naukri, Indeed, Glassdoor, and job boards whose terms forbid it),
                       and the job blogs that a check may read by itself
  job_pages.py         whose page a link leads to, which link leads to the job itself, whether a page says it's closed
  services/
    sources/           every job source, one module each: greenhouse, lever, ashby, smartrecruiters, workable,
                       recruitee, personio, breezy, teamtailor, rippling, workday, eightfold, oracle, jibe, amazon,
                       radancy; zohorecruit, careers_pages (a reader for each company's own page); boards (Adzuna, Jooble, JSearch, SerpApi, Himalayas, Hacker News, RSS); remote_boards (Remote
                       OK, Jobicy, We Work Remotely, Arbeitnow); apify; plans (searches left this month); polite (robots.txt, pacing, rate limits,
                       bot checks, blocked sites, public addresses only: the HTTP client); lanes (reading many sources side by
                       side, a few at once from each server); lookup (is one job still up); describe (one job's text); find (a job by its title, on
                       a company's own site); safe (pasted links); tokens (the platform table, naming a source,
                       detecting a company's board); base (shared types)
    catalog.py         the built-in employer list · catalog_boards.py  the "More employers" boards, from public lists
    catalog_yc.py      the "Y Combinator startups" group
    registry.py        every source, read or not, with its status and counts. A search API or feed is one BOARDS row:
                       its reader, key, plan and wording, used by the check, Settings and the Sources tab alike
    source_status.py   the Sources tab: how each source did on the last check, and trying out a careers link
    discovery.py       one check, step by step · background.py  work that takes a while, one at a time, with its progress
    fetching.py        which sources a check reads, reading each, fetching full descriptions
    texts.py           jobs stored without their description: filled in by later checks, or when you open one
    originals.py       from a page that only lists a job to the company's own posting: when you open the job, and a few a check
    filters.py         whether a posting fits your search: title, level, department, age, place
    fit.py             what a title and a text say: level, years asked for, graduation years, last day to apply
    google_match.py    which of Google's results is the job you asked about
    overview.py        the few numbers around the pages (beside the menu, above the board, at the top of Discover)
    matching.py        the keyword score, the AI's first look at titles and its reviews, the score Discover shows
    pay.py             a job's pay: read from what its posting states or you type, what it means, and how it's written
    pay_estimates.py   what similar jobs really pay, the AI's estimates made from it, and pay you enter
    campus.py          what companies paid at your campus, from a list you have
    listing.py         which jobs are on each Discover tab, their order, one page of them, and the counts
    posting_view.py    a posting as the website shows it
    postings.py        storing postings: one job from many sources, reposts, pay refills, alert-email jobs, imports
    same.py            whether two listings are the same job, one card for all the listings of one, and which are
                       made from a template
    job_boards.py      the job boards read only through their alert emails: names, senders, rules, one row each
    source_labels.py   names for where a posting came from (alert senders, sources)
    closing.py         which stored jobs were taken down: listings, lookups, brakes, alert jobs' twins
    ranking.py         your ratings, the three rankers, the learned model, the measures, comparing AI providers
    semantic.py        the meaning model: download, read, encode · wordpiece.py  its tokenizer, in plain Python
    alerts.py          alerts when something stops working · reminders.py  morning summary, no-reply prompt
    gmail.py / mail.py / email_sync.py     OAuth, Gmail API, classification, pipeline updates
    outreach.py        writing and sending your emails (each once, with a daily limit), who to write to next
    assistant.py       what you ask the AI for: resume reviews, tailoring, letters, answers, prep sheets
    form_answers.py    what the AI answers in an application form while its window is open
    analytics.py       the Analytics page's numbers
    files.py           files kept per account and each resume version's PDF · typeset.py  text → PDF · latex.py  LaTeX → PDF
    claims.py          the numbers and names in a tailored resume that you never gave the AI
    calendar_feed.py   your rounds and deadlines as calendar events · ical.py  calendar files (.ics)
    webpush.py / notify.py  encrypted notifications to your devices
  autofill/            launch (opens the browser in its own process), runner (finds the way, fills, waits for you), page (reads a
                       page), way (the next step) and forms (which boxes are the application), hands (presses and types), planner
                       (what goes where), questions (what a label asks for, and which option says the same), left_to_you (what's still
                       open, and the answers that come for it), drafts (what the AI may answer, what has to back it, and employers' rules on
                       AI), handover (the files that the app and the window pass each other)
  routers/             auth, settings, resumes, applications, analytics, ai, gmail, jobs, outreach, apply, calendar, overview,
                       notifications, ranking. Routes read the request and shape the answer; the work is in services/,
                       which know nothing about requests (tests/test_layers.py checks both)
backend/tests/         API, AI, security, settings, Gmail, discovery, outreach, form filling, migrations, ranking, alerts
backend/e2e_server.py  a throwaway server for the end-to-end tests
frontend/e2e/          Playwright end-to-end tests of the built website
.github/workflows/     ci.yml: lint, types, tests, build and end-to-end tests on every pull request · main.yml: the same for what reaches
                       main untested
frontend/src/
  api/                 typed API client, one file per area (jobs, applications, gmail…); import it as `../api`
  pages/               Board, Discover, Inbox, Outreach, ApplicationPage, Upcoming, Analytics, Resumes, Settings, Login
  components/          what pages share: form (a box, a list, a choice, a switch, the end of a form), ui (headers, tabs, rows, figures…),
                       Feedback (toasts and questions), Modal, Icon, ExternalLink (every link to another site)…, and a folder
                       of parts for each page made of several: application, board, discover, outreach and settings
  hooks.ts             loading, polling, forms and button presses for every page: late answers are dropped, there's one
                       polling loop, a second press is held back, and what went wrong is shown
  kept.ts              a page you come back to is there at once, as you left it
  motion.ts            how pages, dialogs and lists come and go (with the "motion" part of index.css)
  trail.ts             whether a "back" link on a page is a step back
  util.ts              dates, words, file names, links and pay, as every page writes them
  pwa.ts               install prompt, service worker and notification subscriptions
frontend/public/        sw.js (offline page, notifications), offline.html, manifest.webmanifest, icons/
```

## Credits

The board names in **More employers** come from the data lists of Riley Dorrington's [job-board-aggregator](https://github.com/Feashliaa/job-board-aggregator), which are licensed [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/): free to use and share for non-commercial purposes. Job Tracker is a personal, non-commercial tool; using it commercially would need that author's permission for those lists. Only the board names were taken. Every board is read through its platform's own public job API.
