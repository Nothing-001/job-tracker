import type { Application } from './applications'
import { get, patch, post, put, query } from './client'

export interface StillOpen {
  answer: 'open' | 'gone' | 'unclear' | 'unsupported'
  where: string | null // e.g. "Qualcomm's careers site"
  posting: Posting
}

export interface GoogleHit {
  title: string
  company: string
  location: string | null
  publisher: string | null // who Google got it from: the company's own site, LinkedIn, Naukri...
  link: string | null
  direct: boolean // the link goes to the employer's own application page
  posted: string | null
}

export interface GoogleCheck {
  answer: 'listed' | 'not_listed'
  hits: GoogleHit[]
}

/** Where a posting came from: a company's own careers site, a job-alert email, or a job board or feed. */
export type Origin = 'company' | 'alerts' | 'boards'

/** The same job on another site. */
export interface OtherListing {
  id: number
  title: string
  location: string | null
  url: string | null
  site: string // "shine.com"
  pay: Pay | null // what it says the job pays, if it does
}

export interface Posting {
  id: number
  source: string
  source_label: string
  source_link: string | null
  origin: Origin
  url: string | null
  title: string
  company: string
  location: string | null
  description: string | null
  posted_at: string | null
  fetched_at: string
  keyword_score: number
  ai_score: number | null
  ai_summary: string | null
  ai_reasons: string[]
  ai_gaps: string[]
  pay: Pay | null
  status: 'new' | 'saved' | 'dismissed' | 'added' | 'expired'
  application_id: number | null
  score: number
  /** Years of experience the description asks for, when it says. */
  experience_years: number | null
  graduates: string | null // who it's for, when it says: "2026 graduates", "graduates up to 2027"
  deadline: string | null // until when it takes applications, when it says: "apply by 26 Dec", "applications closed 9 Dec"
  not_for_you: string | null // why, when it isn't: made from a template, its deadline, too much experience, other graduation years, or certain to pay too little. The AI skips it
  /** False when description is only its opening (lists send that); api.posting(id) has the whole text. */
  description_full: boolean
  /** Your rating on the Rate tab: 2 good, 1 maybe, 0 no. */
  label: number | null
  semantic_sim: number | null
  /** When the job was taken down. closed_by: 'check' (a check saw it go), 'you' (marked closed), or 'open' (you said
   * it's still open, so checks don't close it again). */
  closed_at: string | null
  closed_by: 'check' | 'you' | 'open' | null
  /** When a check last found it listed. */
  seen_at: string | null
  /** Days since a check last confirmed the job was open; a few when its site is being read. */
  unverified_days: number
  /** Tracking all of India: the job is in a place that isn't one of your cities, so it scores lower. */
  outside_cities: boolean
  /** A job from an alert email or a page that only lists it: the same job on the company's own site, which checks follow. */
  twin_url: string | null
  /** The site of that page: "freshershunt.in". */
  listed_on: string | null
  /** The company's own posting isn't known, and that page may have the way there: api.findOriginal(id) reads it. */
  can_find_own: boolean
  /** That site shows this very text for so many companies: it's made from a template, and there may be no opening behind it. */
  same_text: number | null
  /** Its own site answered that it isn't there. It's closed once that's the answer again on another day. */
  said_gone: boolean
  /** It leads to a form that anybody can make, and only a listing says that it's the company's. */
  unproven_form: boolean
  /** Where else it's listed: this is one card for them all. */
  also_listed: OtherListing[]
}

/** What a job pays, in the server's words (services/pay.py). */
export interface Pay {
  /** "₹8–12 LPA" */
  words: string
  /** whose estimate it is, "AI est."; null when it's stated: in the posting, by you or in another listing of the job */
  estimate: string | null
  /** where it's from */
  note: string
  /** the same as a sentence, for the details; empty where the posting says it, or you do */
  rests_on: string
  source: 'posting' | 'you' | 'listing' | 'adzuna' | 'ai'
}
/** What to list on a Discover tab. The server sorts, filters and counts over every job on it. */
export interface PostingQuery {
  /** the tab: a stored status, or 'closed' or 'unverified' */
  status: string
  q?: string
  origin?: Origin
  sort?: 'match' | 'pay' | 'newest'
  min_score?: number | 'yours' // your own, from Settings
  min_pay?: number | 'yours' // lakhs of rupees a year; a job whose pay isn't known stays
  /** the jobs reaching min_score (the default), the ones below it the AI hasn't reviewed yet, or all the ones below it */
  group?: 'matches' | 'waiting' | 'below'
  offset?: number
  limit?: number
}
export interface PostingPage {
  items: Posting[]
  /** jobs in the group, on every page together */
  total: number
  /** jobs on the tab by where they came from, whichever `origin` was asked for */
  counts: Record<'all' | Origin, number>
  /** below min_score, and the AI hasn't reviewed them yet */
  waiting: number
  /** below min_score for good: reviewed, or asking for more experience than your level */
  reviewed_below: number
  /** not listed at all, because you leave them out in Settings: how many, by why */
  hidden: { level?: number; internship?: number }
  /** reaching min_score but not min_pay, and how many of those only by an estimate */
  pays_less: number
  by_estimate: number
}
/** What a check found. */
export interface CheckResult {
  sources: number
  failed: number
  fetched: number
  added: number
  ai_scored: number
}
export interface RefreshStatus {
  state: 'idle' | 'running' | 'done' | 'error'
  phase?: string
  done?: number
  total?: number
  started_at?: string | null
  finished_at?: string | null
  result: CheckResult | ReviewResult | null
  error?: string | null
}
/** The result of "Review now": how many waiting postings the AI reviewed. */
export interface ReviewResult {
  kind: 'review'
  ai_scored: number
}
export const jobsApi = {
  postings: (which: PostingQuery) => get<PostingPage>(`/api/jobs${query(which)}`),
  posting: (id: number) => get<Posting>(`/api/jobs/${id}`),
  /** For a job stored without its description: read it from the job's own site, now that it's opened. */
  readDescription: (id: number) => post<Posting>(`/api/jobs/${id}/description`),
  findOriginal: (id: number) => post<Posting>(`/api/jobs/${id}/original`),
  /** One of a job's other listings is another job: it gets a card of its own, and keeps it. */
  setApart: (listing: number) => post<Posting>(`/api/jobs/${listing}/apart`),
  refreshJobs: () => post<RefreshStatus>('/api/jobs/refresh'),
  refreshStatus: () => get<RefreshStatus>('/api/jobs/refresh'),
  reviewJobs: (limit = 12) => post<RefreshStatus>(`/api/jobs/review?limit=${limit}`),
  importJob: (body: { url?: string; text?: string; company?: string }) => post<Posting>('/api/jobs/import', body),
  setPostingStatus: (id: number, status: 'new' | 'saved' | 'dismissed') => patch<Posting>(`/api/jobs/${id}`, { status }),
  setPostingClosed: (id: number, closed: boolean) => put<Posting>(`/api/jobs/${id}/closed`, { closed }),
  estimatePay: (id: number) => post<Posting>(`/api/jobs/${id}/pay`),
  /** What you know it pays, as you'd write it ("18-22 LPA"); nothing takes yours back. */
  enterPay: (id: number, text: string) => put<Posting>(`/api/jobs/${id}/pay`, { text }),
  /** Ask the job's own site (or its twin's) right now whether it's still up. */
  checkStillOpen: (id: number) => post<StillOpen>(`/api/jobs/${id}/still-open`),
  /** Is it listed on Google for Jobs, and where from? One JSearch search, only when asked. */
  googleCheck: (id: number) => post<GoogleCheck>(`/api/jobs/${id}/google-check`),
  addPosting: (id: number) => post<Application>(`/api/jobs/${id}/add`),
}
