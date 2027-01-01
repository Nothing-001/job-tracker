# Source coverage report

Where jobs can come from, how the app reads each source (or why it doesn't), and what a live test showed. The same
list, with each source's current status, jobs found and error rate, is in the app: **Discover → Sources → Every
source**. In code it's `backend/app/services/registry.py`.

Checked on 20 December 2026. Every request went through the app's polite client: robots.txt, pacing, and a pause
after any bot check. Terms of service were read on each site's own terms page.

## How to read this

- **Read**: the app reads it on every check.
- **Alerts**: the app doesn't read the site. Its job-alert emails reach the app through Gmail.
- **Not read**: no permitted way in. The reason is given.

Nothing gets past a CAPTCHA, Cloudflare check, sign-in or other access control, and nothing ever submits an
application.

## Job boards

| Source | Method | Status | Why |
|---|---|---|---|
| LinkedIn | Alerts | Not read directly | Its User Agreement forbids scraping and automation. Its job API is only for posting jobs, by approved partners. Alert jobs are matched to the company's own careers site where possible. JSearch (Google for Jobs) also returns many LinkedIn-listed jobs. |
| Naukri | Alerts | Not read directly | Info Edge terms forbid robots and crawling. No public API. |
| Indeed | Alerts | Not read directly | Terms forbid scraping. Its Publisher API is closed to new users. |
| Glassdoor | Alerts | Not read directly | Terms forbid scraping. Its API is closed. |
| Instahyre | Alerts | Not read directly | Jobs are shown to signed-in candidates. Its terms page refuses automated readers (HTTP 403), so it couldn't be confirmed that reading is allowed. |
| Cutshort | Alerts | Not read directly | Terms §7 forbid "systematic or automated data collection". Its API is for approved customers. |
| hirist, iimjobs | Alerts | Not read directly | Info Edge terms forbid robots and crawling. |
| Wellfound | Alerts | Not read directly | Terms §III forbid automated harvesting. Many of its startups also post on Greenhouse, Lever or Ashby, which the app reads. |
| Y Combinator: Work at a Startup | Company boards | Partly covered | Its terms forbid scraping, and it has no public jobs API. Instead, YC startups hiring in India are a catalog group read from their own boards (see below). |
| foundit (Monster India) | Alerts | Not read directly | Its site refuses the app (HTTP 403). |
| Shine | Alerts | Not read directly | Its terms forbid any robot, spider, scraper or deep link (read 28 Dec 2026). |
| Internshala, Unstop, Peerlist, apna, TimesJobs | Alerts | Not read directly | No public API. |

## Search APIs

| Source | Method | Cost | Live test |
|---|---|---|---|
| Adzuna (India) | Official API, your key | Free key for a personal job search | Read (existing) |
| Jooble (India) | Official API, your key | Key on request; its form asks for a phone number | Read (existing) |
| JSearch: Google for Jobs | Licensed API, your key | Free: 200 searches a month (the app stops at 190) | Read (existing). Covers jobs listed on LinkedIn, Indeed, Glassdoor and company pages. |
| SerpApi: Google Jobs | Licensed API, your key | Free: 250 searches a month (the app stops at 240) | Read since 21 December. Covers company careers pages Google lists, including Workday sites the app can't read. Google dropped its lawsuit against SerpApi on 17 Dec 2026, without prejudice. |
| TheirStack | Not read | Free: 200 job credits a month | One credit per job returned, so the free plan reads at most 200 jobs a month. |
| JobsPipe | Not read | Free: 100 requests a month, card on file | A card is needed even on the free plan. |
| Careerjet | Not read | Free affiliate key | A publisher API for websites that show its search for a revenue share. Its terms ban building an independent job database or search index from its data and need a declared fixed IP address; every request needs the viewer's IP, browser string and Referer; apply links go through its tracking domain. India isn't confirmed on its pages. Read on 21 December; not built and not worth a key. |
| Jobvetta, apijobs.dev | Not read | Free early access (50 calls a day); free plan (100 calls a day) | Only found in directory listings, with no official terms to check. |
| fantastic.jobs (Active Jobs DB) | Not read | 14-day free trial only | The paid sibling of the Apify actor. |
| Apify: Career Site Job Listing API (fantastic-jobs) | Paid data API, your token | $0.012 a job and $0.01 a run on Apify's free plan (Store listing, 20 Dec 2026). The app stops at 350 jobs a month (about $4.50, inside Apify's $5 monthly free credit). | **New, not tested live**: needs your `APIFY_TOKEN`. Covered by tests with a mocked Apify. |
| Apify scrapers for LinkedIn, Indeed, Glassdoor | Not read | $0.04 to $5 per 1,000 jobs | They read those sites through rotating proxies, which the sites' terms forbid. No actor was found for Naukri, Wellfound, Instahyre, Cutshort or YC. |
| The Muse | Not read | Free | Its public jobs API answers 404. |

About Apify: the Store's job actors are mostly community scrapers of sites that forbid scraping. The one used here is
different: it's a database of jobs its maker collects from companies' own hiring systems (Greenhouse, Lever, Workday,
Ashby and dozens more). That reaches companies the app has no reader or catalog entry for. Its pricing is listed as
per job. Apify doesn't publish the exact billed event, so watch your Apify usage after the first run.

## Remote-job feeds (read when you allow remote roles)

| Source | Method | Terms the app keeps | Live test (20 Dec) |
|---|---|---|---|
| Himalayas | Public API | Credit and link back | Existing |
| Remote OK | Public JSON feed | Name Remote OK and link to its listing | **New**: 5 of the latest 100 were tech jobs open to Asia or anywhere. 2 were stored. |
| Jobicy | Public API (`geo=india`) | Credit Jobicy, link to the listing | **New**: 11 listed, 4 stored |
| We Work Remotely | RSS feed | Link to the listing | **New**: 10 listed, 3 stored |
| Arbeitnow | Public API | Link back | **New**: 35 remote tech jobs, 5 stored (Berlin-only ones are filtered out) |
| Remotive | Not read | | Its robots.txt asks automated tools not to read its API. |

## Hiring platforms (company boards)

Read through each platform's public job-board feed, the one it publishes for careers pages.

| Platform | Method | Live test |
|---|---|---|
| Greenhouse, Lever, Ashby, SmartRecruiters, Workable, Workday, Eightfold, Oracle, Jibe, Radancy, Amazon | Public job-board APIs | Existing. Workday answers with a Cloudflare bot check on some days (57 of 67 companies on 28 December, 0 to 14 on a good day); the app then leaves them alone for six hours. |
| **Recruitee** | `<company>.recruitee.com/api/offers` | **New**: bunq, 20 jobs, with locations, dates and pay fields |
| **Personio** | `<company>.jobs.personio.de/xml` | **New**: Personio, 74 jobs. Some companies' sites opt out in robots.txt (GoStudent does); the app skips those. |
| **Breezy HR** | `<company>.breezy.hr/json` | **New**: read (demo board, 3 jobs) |
| **Teamtailor** | `<company>.teamtailor.com/jobs.rss` | **New**: Teamtailor, 11 jobs with locations |
| **Rippling** | `ats.rippling.com/api/v2/board/<company>/jobs`; each job's description from its public API, `api.rippling.com` | **New**: Rippling, 755 jobs (88 in India) over 8 pages |
| SAP SuccessFactors | Not read | Its RSS link answers 404 on the sites tried (SAP, Siemens, Nutanix). |
| iCIMS, Taleo, Jobvite | Not read | No public jobs API, only web pages that differ by company. |
| Darwinbox, Keka | Not read | No documented public jobs feed. |

Paste any careers link from the new platforms in **Settings → Companies → Other careers sites**. A plain company name
is now also looked up on Recruitee, Breezy and Rippling.

## Startups and specialist sources

- **Y Combinator startups hiring in India**: a new catalog group of 39 companies, none ticked. It comes from the open
  yc-oss dataset of YC companies (hiring, with India among their locations). Four have a board the app reads, checked
  by hand: Bolna AI, Cardboard, KODO and Leena AI. The rest had no board on any platform the app reads; they're looked
  up weekly while ticked, and link to their websites meanwhile. Left out: three names that matched another company's
  board (Apollo, Rivia, IMT), and three names too common to look up safely.
- **Quant firms**: Tower Research, WorldQuant, IMC and Jump are read from Greenhouse; Graviton, Quadeye and AlphaGrep
  are looked up. Jane Street's own jobs feed works, but none of its 214 openings is in India (NYC, London, Hong Kong,
  Singapore), so no reader was added.
- **AI/ML, software, data, semiconductor and embedded**: these are the catalog's groups (728 employers before this
  change). The More employers group adds 532 boards with India engineering jobs.

## Job blogs (28 December)

Google finds many jobs on blogs that only list them. A check reads a few such pages by itself to find the company's own posting, on
nine blogs whose terms and robots.txt don't forbid it (`MAY_READ` in `backend/app/blocked_sites.py`).

## The unified job store

- **One job, many sources**: a job is stored once. It's matched by its link (job-id parameters such as Indeed's
  `jk=` are kept) or by company, title and place. Each other source that lists it is added to `also_on`, including
  sources that list it in the same check. The registry counts these as "also listed here". Listings of one job that say
  it in other words are stored too, under one card (`services/same.py`; see "One row for one job" in the README).
- **Reposts**: a job put up again after it closed, with the same company and title, links to the earlier posting
  (`repost_of`).
- **Expired jobs**: unchanged. Jobs close only when separate signals agree (see the README), and closed jobs stay in
  the database under Discover → Closed.
- **History**: postings are never deleted by a check. `source_stats` keeps each source's checks, failures, last
  success and last error.

## End-to-end check

On a copy of the 20 December database (436 jobs), migrated to 0006, one real check of 13 new sources stored 15 new
jobs and recorded stats for all 13 sources:

- Bolna: 1
- Remote OK: 2
- Jobicy: 4
- We Work Remotely: 3
- Arbeitnow: 5

The registry showed 12 sources as working. Leena AI's Workable board was rate-limited that minute and is retried on
the next check. Rippling's 88 India jobs were all senior roles, non-engineering roles, or outside NCR, so your
fresher, NCR settings filtered them out.

## Added on 21 December

Read with the app's own readers, each after its robots.txt and with no bot check:

| Company | How | India openings that day |
|---|---|---|
| American Express | Oracle careers site `egug.fa.us2.oraclecloud.com/CX_1` (its own careers page links there) | 86 |
| EXL | Oracle `fa-ewjt-saasfaprod1.fa.ocs.oraclecloud.com/CX_2` | 260 |
| Honeywell | Oracle `ibqbjb.fa.ocs.oraclecloud.com/Honeywell` | 163 |
| Dell | Oracle on its own address `enterpriseplatform.dell.com/careers` (the only own-address host the reader accepts; no robots.txt there) | 64 |
| Expedia Group | Workday `expedia.wd108/search` (its robots.txt allows `/search/`) | 13 |
| Thoughtworks | Ashby `thoughtworks` | 1 |
| Rippling, ThoughtSpot, Mixpanel, Sauce Labs, FourKites, ixigo, Pocket FM, myKaarma, Zeotap, TrueFoundry | Rippling, Greenhouse, SmartRecruiters, Lever, Recruitee boards, found by probing 241 well-known startup names | 1 to 84 each |

The probe kept a board only when it listed an India job and was plainly the right company. Names that landed on a
different company with the same name (a banquet company called Porter, a US company called Navi) were dropped.

Still read through alerts only, each checked on 21 December: Apple, Meta, Uber, IBM, SAP, Walmart, Flipkart,
Goldman Sachs, Zerodha and the other companies whose pages show no public board; NXP, EA
(bot check), Siemens (access refused), Bloomberg and Sandisk (Avature, no reader); HARMAN, Thales, ABB, Xylem, DBS,
Lowe's and Cohesity (robots.txt opts out).

### Careers pages read on 21 December, and the ones left alone

A site's robots.txt allowing a page isn't enough: its terms of use were read as well.

| Site | Result |
|---|---|
| Google Careers | Read. Its terms only forbid automated access that robots.txt disallows. robots.txt keeps tools off `page=N`, so a check reads page one of a search for each of your roles (up to 20 jobs each), never more. |
| Zoho (Zoho Recruit) | Read, from the RSS feed the site publishes for job boards and search engines. Any `*.zohorecruit.com/.in/.eu` site works the same way. |
| D. E. Shaw India | Read. Its terms forbid scraping only where robots.txt disallows it, and the careers page is allowed. |
| SAP | Not read. Its terms of use forbid bots, scrapers and automated extraction. |
| Siemens' software site (`jobs.sw.siemens.com`, 1 January 2027) | Its list isn't read. robots.txt allows it, but section 6.2 of siemens.com's terms of use forbids text and data mining and automated scraping. Google finds its jobs. |
| Nutanix | Not read. Its terms forbid any robot, spider or scraper without written permission. |
| Apple, Flipkart, Meta | Not read. Their terms forbid robots, spiders, scrapers or automated collection. |
| Walmart, Goldman Sachs, Uber (its job feed) | Not read. Their robots.txt disallows it. |
| MakeMyTrip | Read, from the JSON its careers page loads for visitors (`/api/jobs`, and `/api/jobDetails` for one job's text). No robots.txt rules, and its user agreement has no clause on automated access. |
| MediaTek | Read, from the job list its careers page asks for (`/api/trpc/job.getJobs`). robots.txt keeps tools off only `/strapi/`, and its terms of use have no clause on automated access. India jobs only. |
| Tata Elxsi | Read, from the openings on its careers page. robots.txt allows it, and its terms of use have no clause on automated access. |
| IBM | Not read. Its terms of use forbid "any robot, spider, site search/retrieval application" that retrieves or indexes the site. |
| KPIT | Not read. Its job list sits behind a reCAPTCHA, and the app never gets past one. |
| ZS | Not read. Its careers site showed an "Application Maintenance" page on 21 December. |
| Zerodha | Not read. Its page listed 2 openings, both legal roles. |
| Info Edge | Not read. Its terms weren't confirmed, and its other sites (Naukri, Hirist, iimjobs) forbid automated reading. |

## What doesn't work, and why

- LinkedIn, Naukri, Indeed, Glassdoor, Instahyre, Cutshort, hirist, iimjobs, Wellfound, foundit and the other Indian
  boards: not read directly. Their terms or their sites forbid it. Alert emails cover them.
- Workday companies on some days, and Himalayas: Cloudflare bot checks. The app waits and never tries to get past one.
- Apify: not tested live, because it needs your token and is paid per job.
- SuccessFactors, iCIMS, Taleo, Jobvite, Darwinbox, Keka: no public feed.
- Remotive: opted out in robots.txt. The Muse: API gone.
- **Telegram job channels:** not read. Telegram's Terms for Content Licensing allow access to what people post only as
  an ordinary user, or through a Telegram client or bot that follows its API terms, and they ban scraping and
  aggregation for AI. The public preview pages (`t.me/s/...`) are for people, so the app doesn't read them. A bot would
  only see channels it was added to, which you don't run. Open the channel yourself and use **Discover → Import a job**
  on the ones you like.
- **WhatsApp groups and channels:** not read. Its terms forbid automated access, groups are private, and the business
  API only sends messages. Tools that drive WhatsApp Web get accounts banned. Use **Import a job** the same way.

## Added on 1 January 2027

Employers from the placement list of Kush's campus, 2019 to 2023. Read with the app's own readers, with the openings in India that night:

| Company | How | India openings that night |
|---|---|---|
| BNY, Akamai | Oracle careers sites | 124, 10 |
| Lam Research, NetApp, HSBC, Amdocs | Eightfold | 60, 19, 17, 2 |
| Nagarro, Experian, Wabtec, Arista Networks, Blend, Shipsy, Skit.ai, Kore.ai, Espressif Systems | SmartRecruiters | 179, 39, 33, 27, 9, 4, 2, 1, 1 |
| Headout, Bloomreach, Celigo, Teikametrics | Ashby, Greenhouse | 5, 1, 1, 1 |
| Postman, Junglee Games | Workday (`postman.wd108/careers`, `flutterbe.wd3/Junglee_Games`) | 16, 1 |
| Comcast | Workday (`comcast.wd115/Comcast_Careers`) | 22, at the check of 1 January, 12:51 |
| GE Vernova, Vanguard, KLA, Blue Yonder, F5, NCR Voyix | Workday | over 150, 84, 64, 52, 43, 42, at the check of 2 January, 00:37: until then its servers answered with bot checks |
| Northern Trust, Wells Fargo, Q2, Mavenir, Itron, FICO | Workday | 25, 23, 20, 15, 8, 7, at the same check |
| Amadeus | Workday (`amadeus.wd502/jobs`, where its careers page leads; the address from a search result answered with an error) | 6, on 2 January |
| Citi, Synchrony | Workday | Not read: their robots.txt keeps tools off their careers sites |

Not read: Intuit and Biz2X (their terms forbid automated reading), Palo Alto Networks (its terms don't clearly allow it), EY and Genpact (HTTP 403, not on the list), Barco, Axtria and PayU (SuccessFactors), GoKwik (Keka), CleverTap (Kula, whose terms forbid robots), and Addverb, GreyOrange, INDmoney, JustCall, MathWorks,
OfBusiness, OYO, slice, SLB, Times Internet and udaan (lists that a script fills in, or no list that could be found).
