import type { Application } from './applications'
import { json, request } from './client'
import type { SourceReport } from './sources'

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
  over_level: boolean // asks for more experience than your level: the AI doesn't review it
  /** False when description is only its opening (lists send that); api.posting(id) has the whole text. */
  description_full?: boolean
  /** Your rating on the Rate tab: 2 good, 1 maybe, 0 no. */
  label?: number | null
  semantic_sim?: number | null
  /** When the job was taken down. closed_by: 'check' (a check saw it go), 'you' (marked closed), or 'open' (you said
   * it's still open, so checks don't close it again). */
  closed_at?: string | null
  closed_by?: 'check' | 'you' | 'open' | null
  /** When a check last found it listed. */
  seen_at?: string | null
  /** Days since a check last confirmed the job was open; a few when its site is being read. */
  unverified_days?: number
  /** Tracking all of India: the job is in a place that isn't one of your cities, so it scores lower. */
  outside_cities?: boolean
  /** A job from an alert email (LinkedIn...): the same job on the company's own site, which the checks follow. */
  twin_url?: string | null
}

/** A pay range: stated in the posting, Adzuna's estimate, or the AI's estimate (never more than medium confidence). */
export interface Pay {
  min: number | null
  max: number | null
  currency: string
  period: 'year' | 'month' | 'week' | 'day' | 'hour'
  source: 'posting' | 'adzuna' | 'ai'
  confidence: 'low' | 'medium' | 'high'
  note: string
}
/** What to list on a Discover tab. The server sorts, filters and counts over every job on it. */
export interface PostingQuery {
  /** the tab: a stored status, or 'closed' or 'unverified' */
  status: string
  q?: string
  origin?: Origin
  sort?: 'match' | 'pay' | 'newest'
  min_score?: number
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
}
export interface DiscoveryResult {
  kind?: 'check'
  fetched: number
  added: number
  ai_scored: number
  errors: string[]
  sources: SourceReport[]
  seconds: number
}
export interface RefreshStatus {
  state: 'idle' | 'running' | 'done' | 'error'
  phase?: string
  done?: number
  total?: number
  started_at?: string | null
  finished_at?: string | null
  result: DiscoveryResult | ReviewResult | null
  error?: string | null
}
/** The result of "Review now": how many waiting postings the AI reviewed. */
export interface ReviewResult {
  kind: 'review'
  ai_scored: number
}
export const jobsApi = {
  estimatePay: (postingId: number) => request<Posting>(`/api/jobs/${postingId}/pay`, { method: 'POST' }),

  // discovery
  postings: (query: PostingQuery) => {
    const asked = Object.entries(query).filter(([, v]) => v !== undefined && v !== '')
    return request<PostingPage>(`/api/jobs?${new URLSearchParams(asked.map(([k, v]) => [k, String(v)]))}`)
  },
  posting: (id: number) => request<Posting>(`/api/jobs/${id}`),
  jobCount: () => request<{ new: number; strong: number }>('/api/jobs/count'),
  refreshJobs: () => request<RefreshStatus>('/api/jobs/refresh', { method: 'POST' }),
  refreshStatus: () => request<RefreshStatus>('/api/jobs/refresh'),
  reviewJobs: (limit = 12) => request<RefreshStatus>(`/api/jobs/review?limit=${limit}`, { method: 'POST' }),
  importJob: (body: { url?: string; text?: string; company?: string }) =>
    request<Posting>('/api/jobs/import', { method: 'POST', body: json(body) }),
  setPostingStatus: (id: number, status: 'new' | 'saved' | 'dismissed') =>
    request<Posting>(`/api/jobs/${id}`, { method: 'PATCH', body: json({ status }) }),
  setPostingClosed: (id: number, closed: boolean) =>
    request<Posting>(`/api/jobs/${id}/closed`, { method: 'PUT', body: json({ closed }) }),
  /** Ask the job's own site (or its twin's) right now whether it's still up. */
  checkStillOpen: (id: number) =>
    request<StillOpen>(`/api/jobs/${id}/still-open`, { method: 'POST' }),
  /** Is it listed on Google for Jobs, and where from? One JSearch search, only when asked. */
  googleCheck: (id: number) => request<GoogleCheck>(`/api/jobs/${id}/google-check`, { method: 'POST' }),
  addPosting: (id: number) => request<Application>(`/api/jobs/${id}/add`, { method: 'POST' }),
}
