// Thin typed client for the FastAPI backend.

export const STATUSES = [
  'wishlist',
  'applied',
  'oa',
  'interviewing',
  'offer',
  'rejected',
  'withdrawn',
  'ghosted',
] as const
export type Status = (typeof STATUSES)[number]

export const ROLE_TYPES = ['sde', 'ds', 'ml', 'embedded', 'other'] as const
export type RoleType = (typeof ROLE_TYPES)[number]

export const ROUND_TYPES = [
  'oa',
  'dsa',
  'cs_fundamentals',
  'system_design',
  'project_deep_dive',
  'ml_theory',
  'behavioral',
  'hr',
  'managerial',
  'other',
] as const
export type RoundType = (typeof ROUND_TYPES)[number]

export const OUTCOMES = ['pending', 'cleared', 'failed'] as const
export type Outcome = (typeof OUTCOMES)[number]

export const SOURCES = [
  'linkedin',
  'naukri',
  'company_site',
  'workday',
  'greenhouse',
  'lever',
  'wellfound',
  'instahyre',
  'unstop',
  'referral',
  'campus',
  'ps2',
  'email',
  'discover',
  'other',
]

export const LABELS: Record<string, string> = {
  wishlist: 'Wishlist',
  applied: 'Applied',
  oa: 'OA',
  interviewing: 'Interviewing',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
  ghosted: 'Ghosted',
  sde: 'SDE',
  ds: 'Data Science',
  ml: 'ML / AI',
  embedded: 'Embedded / Firmware',
  other: 'Other',
  dsa: 'DSA',
  cs_fundamentals: 'CS fundamentals',
  system_design: 'System design',
  project_deep_dive: 'Project deep-dive',
  ml_theory: 'ML theory',
  behavioral: 'Behavioral',
  hr: 'HR',
  managerial: 'Managerial',
  pending: 'Pending',
  cleared: 'Cleared',
  failed: 'Failed',
  linkedin: 'LinkedIn',
  naukri: 'Naukri',
  company_site: 'Company site',
  workday: 'Workday',
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  wellfound: 'Wellfound',
  instahyre: 'Instahyre',
  unstop: 'Unstop',
  referral: 'Referral',
  campus: 'Campus',
  ps2: 'PS-II',
  email: 'Email',
  discover: 'Discover',
  adzuna: 'Adzuna',
  manual: 'Imported',
  application_received: 'Application received',
  oa_invite: 'Assessment',
  interview_invite: 'Interview',
  rejection: 'Rejection',
  job_alert: 'Job alert',
  recruiter: 'Recruiter',
  follow_up: 'Follow-up',
  thank_you: 'Thank-you',
  referral_request: 'Referral request',
  reply: 'Reply',
  custom: 'Custom',
  alumni: 'Alumni',
  hiring_manager: 'Hiring manager',
}
export const label = (k: string | null | undefined) => (k ? (LABELS[k] ?? k) : '—')

export interface User {
  id: number
  email: string
  name: string
}

export interface ReviewIssue {
  severity: 'high' | 'medium' | 'low'
  section: string
  problem: string
  fix: string
}
export interface ResumeReview {
  overall_score: number
  summary: string
  strengths: string[]
  issues: ReviewIssue[]
  bullet_rewrites: { original: string; rewritten: string; why: string }[]
  missing_sections: string[]
  ats_notes: string[]
}

export interface Resume {
  id: number
  name: string
  description: string | null
  link: string | null
  content: string | null
  parent_id: number | null
  application_id: number | null
  review: ResumeReview | null
  pdf_path: string | null
  created_at: string
}

export interface Round {
  id: number
  application_id: number
  round_type: RoundType
  title: string | null
  scheduled_at: string | null
  outcome: Outcome
  struggled_topics: string[]
  questions: string | null
  notes: string | null
}
export interface RoundWithApp extends Round {
  company: string
  role: string
}

export interface ApplicationFields {
  company: string
  role: string
  role_type: RoleType
  location: string | null
  source: string | null
  job_url: string | null
  status: Status
  resume_version_id: number | null
  applied_on: string | null
  deadline: string | null
  follow_up_on: string | null
  notes: string | null
  jd_text: string | null
}

export interface Application extends ApplicationFields {
  id: number
  created_at: string
  updated_at: string
  resume_name: string | null
  round_count: number
  ghost_snooze_until: string | null
}

export interface AppEvent {
  id: number
  kind: string
  detail: string
  created_at: string
}

export interface ApplicationDetail extends Application {
  rounds: Round[]
  events: AppEvent[]
}

export interface RateRow {
  key: string
  applied: number
  shortlisted: number
  offers: number
  shortlist_rate: number
}

export interface Analytics {
  total: number
  by_status: Record<string, number>
  funnel: { applied: number; shortlisted: number; interviewed: number; offers: number }
  by_role_type: RateRow[]
  by_resume: RateRow[]
  by_source: RateRow[]
  rounds_by_type: { round_type: string; cleared: number; failed: number; pending: number }[]
  top_struggled_topics: { topic: string; count: number; failed_count: number }[]
}

export interface TailorOutput {
  tailored_resume: string
  match_score_before: number
  match_score_after: number
  matched_keywords: string[]
  missing_keywords: string[]
  changes: { section: string; change: string; reason: string }[]
  gaps: string[]
  placeholders: string[]
}
export interface PrepOutput {
  pitch: string
  focus_topics: { topic: string; why: string; priority: 'high' | 'medium' | 'low' }[]
  likely_questions: { round_type: string; question: string; what_they_look_for: string }[]
  project_deep_dive: { project: string; question: string; answer_hint: string }[]
  behavioral: { question: string; story_hint: string }[]
  questions_to_ask: string[]
}
export type AIKind = 'tailor' | 'cover_letter' | 'screening_answer' | 'prep'
export interface AIOutput {
  id: number
  application_id: number
  kind: AIKind
  input: Record<string, unknown>
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  output: any
  created_at: string
}
export interface AIStatus {
  provider: string
  available: boolean
  detail: string
  usage: string // today's AI requests since the app started; empty when none
}

export interface Profile {
  first_name: string
  last_name: string
  email: string
  phone: string
  city: string
  country: string
  linkedin_url: string
  github_url: string
  portfolio_url: string
  college: string
  degree: string
  major: string
  graduation_year: string
  cgpa: string
  current_company: string
  current_title: string
  experience_years: string
  notice_period: string
  current_ctc: string
  expected_ctc: string
  work_authorized: boolean | null
  needs_sponsorship: boolean | null
  willing_to_relocate: boolean | null
  how_heard: string
}
export interface SavedAnswer {
  question: string
  answer: string
}
export interface Preferences {
  roles: string[]
  locations: string[]
  remote_ok: boolean
  level: 'intern' | 'fresher' | 'junior' | 'any'
  exclude_keywords: string[]
  max_age_days: number
  companies: string[]
  career_sites: string[]
  use_adzuna: boolean
  use_jooble: boolean
  use_himalayas: boolean
  use_hn: boolean
  rss_feeds: string[]
  min_score: number
  ai_per_run: number
  auto_discover: boolean
  ranker: 'keywords' | 'meaning' | 'learned'
  notify_matches: boolean
  notify_alerts: boolean
  notify_digest: boolean
  digest_hour: number
  time_zone: string
  ghost_after_days: number
}
export interface SettingsData {
  profile: Profile
  answers: SavedAnswer[]
  preferences: Preferences
  discovery_ran_at: string | null
  is_owner: boolean
  features: { gmail: boolean; adzuna: boolean; jooble: boolean; autofill: boolean; scheduler: boolean }
}
export interface GmailAccount {
  id: number
  email: string
  status: 'ok' | 'reauth' | 'error'
  last_error: string | null
  is_default_sender: boolean
  last_synced_at: string | null
}
export interface GmailStatus {
  configured: boolean
  redirect_uri: string // the laptop's callback (GOOGLE_REDIRECT_URI)
  redirect_uris: string[] // every callback a connection can use now: the laptop's, and the Tailscale link's while it's on
  accounts: GmailAccount[]
}
export interface SyncResult {
  account: string
  fetched: number
  new: number
  updated: number
  created: number
  postings: number
  errors: string[]
}
export interface InboxEmail {
  id: number
  account_email: string
  from_email: string
  from_name: string
  subject: string
  snippet: string
  received_at: string
  category: string
  company: string | null
  role: string | null
  application_id: number | null
  application_label: string | null
  action: string | null
  details: { link?: string; event_time?: string; deadline?: string; summary?: string }
  processed_by: string
  ignored: boolean
}
export interface StillOpen {
  answer: 'open' | 'gone' | 'unclear' | 'unsupported'
  where: string | null // e.g. "Qualcomm's careers site"
  posting: Posting
}

export interface Posting {
  id: number
  source: string
  source_label: string
  source_link: string | null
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
  /** A job from an alert email (LinkedIn...): the same job on the company's own site, which the checks follow. */
  twin_url?: string | null
}

export type Ranker = 'keywords' | 'meaning' | 'learned'

export interface RankingMetric {
  name: string
  label: string
  n: number
  precision_at_10: number
  ndcg_at_10: number
  auc: number | null
}

export interface ProviderResult {
  name: string
  label: string
  scored?: number
  seconds?: number
  precision?: number | null
  auc?: number | null
  mean_gap?: number | null
  rank_agreement?: number | null
  error?: string
}

export interface RankingInfo {
  ranker: Ranker
  labels: { good: number; maybe: number; no: number }
  evaluation: { metrics: RankingMetric[]; random_precision: number | null; note?: string }
  learned_ready: boolean
  learned_note: string
  model_trained_at: string | null
  meaning: { state: 'ready' | 'missing' | 'downloading' | 'error' | 'no-packages'; detail: string; busy: boolean }
  providers: { at: string; postings: number; providers: ProviderResult[]; note?: string } | null
  compare: { state: 'running' | 'done' | 'error'; detail: string } | null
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
export interface SourceReport {
  token: string
  label: string
  company_id: string | null
  ok: boolean
  fetched: number
  kept: number
  error: string | null
  seconds: number
  resolved: string | null
  /** Left out on purpose: 'robots' (the site asks automated tools not to read it) or 'no_feed' (no public job feed). */
  skipped: SkipReason | null
  /** Read only in part (e.g. rate-limited after the first pages): what happened. */
  note: string | null
  /** Openings left out, by reason (keys of SourcesData.drop_reasons). */
  dropped: Record<string, number>
}
export type SkipReason = 'robots' | 'no_feed'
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
export interface SourceStatus {
  token: string
  platform: string
  /** Which of the company's boards this is (a Workday site name), for companies with several. */
  board: string
  careers_url: string | null
  ok: boolean | null
  fetched: number | null
  kept: number | null
  error: string | null
  skipped: SkipReason | null
  resolved: string | null
  note: string | null
  dropped: Record<string, number>
}
export interface CatalogCompany {
  id: string
  name: string
  group: string
  hubs: string[]
  automatic: boolean
  portal: string | null
  note: string
  default: boolean
  selected: boolean
  sources: SourceStatus[]
}
export interface BoardStatus {
  id: 'adzuna' | 'jooble' | 'himalayas' | 'hn'
  name: string
  enabled: boolean
  configured: boolean
  setup: string
  ok: boolean | null
  fetched: number | null
  kept: number | null
  error: string | null
  dropped: Record<string, number>
}
export interface SourcesData {
  groups: { id: string; name: string }[]
  companies: CatalogCompany[]
  custom: (SourceStatus & { label: string })[]
  boards: BoardStatus[]
  feeds: { url: string; ok: boolean | null; fetched: number | null; kept: number | null; error: string | null; skipped: SkipReason | null }[]
  alerts: { id: string; name: string; setup_url: string | null }[]
  last_run: {
    ran_at: string
    seconds: number
    fetched: number
    added: number
    ai_scored: number
    /** Jobs taken down since the check before, ones listed again, ones looked up one by one, and alert jobs matched
     * to the same job on the company's own site. */
    closing?: {
      closed: number
      reopened: number
      looked_up: number
      twins: number
      held?: string[] // sources whose check would have closed too many jobs at once
      suspect?: string[] // sources that listed under half as many jobs as the time before
      /** what each platform's lookups answered, e.g. { workday: { open: 3, gone: 1, unclear: 2 } } */
      answers?: Record<string, { open?: number; gone?: number; unclear?: number }>
    } | null
    /** Sources read; companies with no public feed or that opted out aren't counted as read or failed. */
    read?: number
    no_feed?: number
    opted_out?: number
    failed?: number
    /** of the failed: sources that answered with a bot check (Cloudflare's "Just a moment..." page) */
    bot_checks?: number
  } | null
  planned: number
  /** What each reason an opening was left out means, e.g. location → "somewhere else". */
  drop_reasons: Record<string, string>
}
export interface SourceCheck {
  token: string
  resolved: string | null
  platform: string
  company: string | null
  careers_url: string | null
  fetched: number
  in_india: number
  sample: { title: string; location: string | null }[]
}
export interface Contact {
  id: number
  name: string
  email: string
  company: string | null
  title: string | null
  relation: string
  linkedin_url: string | null
  notes: string | null
  source: string
  last_contacted_at: string | null
  created_at: string
}
export type ContactInput = Omit<Contact, 'id' | 'source' | 'last_contacted_at' | 'created_at'>
export interface Draft {
  id: number
  kind: string
  status: 'draft' | 'sent' | 'failed'
  to_email: string
  to_name: string | null
  subject: string
  body: string
  account_id: number | null
  account_email: string | null
  contact_id: number | null
  application_id: number | null
  application_label: string | null
  reply_to_email_id: number | null
  error: string | null
  created_at: string
  sent_at: string | null
}
export interface DraftCreate {
  kind?: string
  to_email?: string | null
  to_name?: string | null
  contact_id?: number | null
  application_id?: number | null
  reply_to_email_id?: number | null
  account_id?: number | null
  subject?: string | null
  body?: string | null
  generate?: boolean
  instructions?: string | null
}
export interface Suggestion {
  kind: 'follow_up' | 'thank_you'
  application_id: number
  company: string
  role: string
  reason: string
  contact_id: number | null
  contact_name: string | null
}
export interface AutofillResult {
  status: 'none' | 'done'
  ok?: boolean
  filled?: number
  needs_input?: string[]
  left_alone?: string[]
  error?: string | null
}
export interface AutofillStatus {
  enabled: boolean
  playwright_installed: boolean
  is_owner: boolean
  browser: string
}

const BASE = import.meta.env.VITE_API_URL ?? ''
const TOKEN_KEY = 'jt_token'

export const tokenStore = {
  get: () => {
    try {
      return localStorage.getItem(TOKEN_KEY)
    } catch {
      return null
    }
  },
  set: (t: string | null) => {
    try {
      if (t) localStorage.setItem(TOKEN_KEY, t)
      else localStorage.removeItem(TOKEN_KEY)
    } catch {
      /* storage unavailable */
    }
  },
}

export interface CalendarInfo {
  enabled: boolean
  path: string | null // the feed's address on the server, /api/calendar/<secret>.ics
  public_origin: string | null // the public link while it's on
  private_origin: string | null // the same address while only your Tailscale devices can reach it
  tz: string | null
}

export interface PushDevice {
  id: number
  label: string
  endpoint: string
  created_at: string
  last_sent_at: string | null
  last_error: string | null
}

export interface NotifySettings {
  matches: boolean
  alerts: boolean
  digest: boolean
  digest_hour: number
  time_zone: string
  ghost_after_days: number
}

export interface AlertInfo {
  id: number
  kind: string
  title: string
  detail: string
  url: string
  first_at: string
  last_at: string
  notified_at: string | null
}

export interface NotificationsInfo {
  public_key: string
  devices: PushDevice[]
  settings: NotifySettings
  alerts: AlertInfo[]
}

export interface RestoreCheck {
  ok: boolean
  checked_at: string
  copy: string | null
  rows?: Record<string, number>
  pages?: number
  pages_ok?: number
  problems: string[]
  warnings: string[]
}

export interface BackupStatus {
  enabled: boolean
  newest: { name: string; at: string; bytes: number } | null
  count: number
  mirror: string | null
  mirrored: boolean
  problem: string | null
  restore: RestoreCheck | null
}

export interface QuietApplication {
  id: number
  company: string
  role: string
  status: Status
  last_news: string
  days: number
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

let onUnauthorized: () => void = () => {}
export const setUnauthorizedHandler = (fn: () => void) => {
  onUnauthorized = fn
}

async function send(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (typeof init.body === 'string') headers.set('Content-Type', 'application/json')
  let res: Response
  try {
    res = await fetch(BASE + path, { ...init, headers })
  } catch {
    throw new ApiError(0, "Can't reach the server. Is the backend running?")
  }
  if (res.status === 401 && token) onUnauthorized()
  if (!res.ok) {
    let msg = res.status === 502 && !res.headers.get('content-type')?.includes('json') ? "Can't reach the backend (is it running on port 8000?)" : res.statusText
    try {
      const body = await res.json()
      if (typeof body.detail === 'string') msg = body.detail
      else if (Array.isArray(body.detail) && body.detail[0]) {
        const d = body.detail[0]
        const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : ''
        msg = `${field ? `${String(field).replace(/_/g, ' ')}: ` : ''}${String(d.msg).replace(/^Value error, /, '')}`
      }
    } catch {
      /* non-JSON error */
    }
    throw new ApiError(res.status, msg)
  }
  return res
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await send(path, init)
  return (res.status === 204 ? undefined : await res.json()) as T
}

const json = (body: unknown) => JSON.stringify(body)

export const api = {
  authOptions: () => request<{ registration_open: boolean }>('/api/auth/options'),
  register: (email: string, name: string, password: string) =>
    request<{ access_token: string }>('/api/auth/register', {
      method: 'POST',
      body: json({ email, name, password }),
    }),
  login: (email: string, password: string) =>
    request<{ access_token: string }>('/api/auth/login', {
      method: 'POST',
      body: new URLSearchParams({ username: email, password }),
    }),
  me: () => request<User>('/api/auth/me'),

  listApplications: (params: { q?: string; role_type?: string } = {}) => {
    const qs = new URLSearchParams(Object.entries(params).filter(([, v]) => v) as [string, string][])
    return request<Application[]>(`/api/applications${qs.size ? `?${qs}` : ''}`)
  },
  getApplication: (id: number) => request<ApplicationDetail>(`/api/applications/${id}`),
  createApplication: (body: Partial<ApplicationFields>) =>
    request<Application>('/api/applications', { method: 'POST', body: json(body) }),
  updateApplication: (id: number, body: Partial<ApplicationFields>) =>
    request<ApplicationDetail>(`/api/applications/${id}`, { method: 'PATCH', body: json(body) }),
  deleteApplication: (id: number) => request<void>(`/api/applications/${id}`, { method: 'DELETE' }),

  listRounds: () => request<RoundWithApp[]>('/api/rounds'),
  addRound: (appId: number, body: Partial<Round>) =>
    request<Round>(`/api/applications/${appId}/rounds`, { method: 'POST', body: json(body) }),
  updateRound: (id: number, body: Partial<Round>) =>
    request<Round>(`/api/rounds/${id}`, { method: 'PATCH', body: json(body) }),
  deleteRound: (id: number) => request<void>(`/api/rounds/${id}`, { method: 'DELETE' }),

  listResumes: () => request<Resume[]>('/api/resumes'),
  createResume: (body: Partial<Resume>) => request<Resume>('/api/resumes', { method: 'POST', body: json(body) }),
  updateResume: (id: number, body: Partial<Resume>) =>
    request<Resume>(`/api/resumes/${id}`, { method: 'PUT', body: json(body) }),
  deleteResume: (id: number) => request<void>(`/api/resumes/${id}`, { method: 'DELETE' }),

  analytics: () => request<Analytics>('/api/analytics'),

  aiStatus: () => request<AIStatus>('/api/ai/status'),
  estimatePay: (postingId: number) => request<Posting>(`/api/jobs/${postingId}/pay`, { method: 'POST' }),
  reviewResume: (id: number, body: { target_role_type?: string | null; jd_text?: string | null } = {}) =>
    request<Resume>(`/api/resumes/${id}/review`, { method: 'POST', body: json(body) }),
  tailor: (appId: number, resume_id: number, use_for_application = true) =>
    request<{ resume: Resume; output: AIOutput }>(`/api/applications/${appId}/tailor`, {
      method: 'POST',
      body: json({ resume_id, use_for_application }),
    }),
  coverLetter: (appId: number, body: { resume_id?: number | null; tone?: string; max_words?: number }) =>
    request<AIOutput>(`/api/applications/${appId}/cover-letter`, { method: 'POST', body: json(body) }),
  answer: (appId: number, body: { question: string; resume_id?: number | null; max_words?: number }) =>
    request<AIOutput>(`/api/applications/${appId}/answer`, { method: 'POST', body: json(body) }),
  prep: (appId: number, body: { resume_id?: number | null }) =>
    request<AIOutput>(`/api/applications/${appId}/prep`, { method: 'POST', body: json(body) }),
  aiOutputs: (appId: number) => request<AIOutput[]>(`/api/applications/${appId}/ai-outputs`),

  // account
  changePassword: (current_password: string, new_password: string) =>
    request<{ access_token: string }>('/api/auth/change-password', { method: 'POST', body: json({ current_password, new_password }) }),
  logoutAll: () => request<void>('/api/auth/logout-all', { method: 'POST' }),
  deleteAccount: (password: string) => request<void>('/api/auth/delete-account', { method: 'POST', body: json({ password }) }),

  // settings
  settings: () => request<SettingsData>('/api/settings'),
  saveProfile: (p: Profile) => request<Profile>('/api/settings/profile', { method: 'PUT', body: json(p) }),
  saveAnswers: (items: SavedAnswer[]) => request<SavedAnswer[]>('/api/settings/answers', { method: 'PUT', body: json({ items }) }),
  savePreferences: (p: Preferences) => request<Preferences>('/api/settings/preferences', { method: 'PUT', body: json(p) }),

  // gmail + inbox
  gmailStatus: () => request<GmailStatus>('/api/gmail/status'),
  // Google sends the browser back to the address the connection started from (the app, or the dev server).
  gmailConnect: () => request<{ url: string }>(`/api/gmail/connect?return_to=${encodeURIComponent(window.location.origin)}`),
  gmailSync: (id: number) => request<SyncResult>(`/api/gmail/accounts/${id}/sync`, { method: 'POST' }),
  gmailSetDefault: (id: number) =>
    request<GmailAccount>(`/api/gmail/accounts/${id}`, { method: 'PATCH', body: json({ is_default_sender: true }) }),
  gmailDisconnect: (id: number) => request<void>(`/api/gmail/accounts/${id}`, { method: 'DELETE' }),
  emails: (params: { category?: string; include_other?: boolean; application_id?: number } = {}) => {
    const qs = new URLSearchParams()
    if (params.category) qs.set('category', params.category)
    if (params.include_other) qs.set('include_other', 'true')
    if (params.application_id) qs.set('application_id', String(params.application_id))
    return request<InboxEmail[]>(`/api/emails${qs.size ? `?${qs}` : ''}`)
  },
  updateEmail: (id: number, body: { application_id?: number | null; ignored?: boolean }) =>
    request<InboxEmail>(`/api/emails/${id}`, { method: 'PATCH', body: json(body) }),

  // discovery
  postings: (status = 'new', q = '', source = '') => {
    const qs = new URLSearchParams({ status })
    if (q) qs.set('q', q)
    if (source) qs.set('source', source)
    return request<Posting[]>(`/api/jobs?${qs}`)
  },
  posting: (id: number) => request<Posting>(`/api/jobs/${id}`),
  jobCount: () => request<{ new: number; strong: number }>('/api/jobs/count'),
  refreshJobs: () => request<RefreshStatus>('/api/jobs/refresh', { method: 'POST' }),
  refreshStatus: () => request<RefreshStatus>('/api/jobs/refresh'),
  reviewJobs: (limit = 12) => request<RefreshStatus>(`/api/jobs/review?limit=${limit}`, { method: 'POST' }),
  jobSources: () => request<SourcesData>('/api/jobs/sources'),
  checkSource: (source: string) => request<SourceCheck>('/api/jobs/sources/check', { method: 'POST', body: json({ source }) }),
  importJob: (body: { url?: string; text?: string; company?: string }) =>
    request<Posting>('/api/jobs/import', { method: 'POST', body: json(body) }),
  setPostingStatus: (id: number, status: 'new' | 'saved' | 'dismissed') =>
    request<Posting>(`/api/jobs/${id}`, { method: 'PATCH', body: json({ status }) }),
  setPostingClosed: (id: number, closed: boolean) =>
    request<Posting>(`/api/jobs/${id}/closed`, { method: 'PUT', body: json({ closed }) }),
  /** Ask the job's own site (or its twin's) right now whether it's still up. */
  checkStillOpen: (id: number) =>
    request<StillOpen>(`/api/jobs/${id}/still-open`, { method: 'POST' }),
  addPosting: (id: number) => request<Application>(`/api/jobs/${id}/add`, { method: 'POST' }),

  // outreach
  contacts: () => request<Contact[]>('/api/contacts'),
  createContact: (c: ContactInput) => request<Contact>('/api/contacts', { method: 'POST', body: json(c) }),
  updateContact: (id: number, c: ContactInput) => request<Contact>(`/api/contacts/${id}`, { method: 'PUT', body: json(c) }),
  deleteContact: (id: number) => request<void>(`/api/contacts/${id}`, { method: 'DELETE' }),
  drafts: (status: 'draft' | 'sent' | 'failed' | 'all' = 'draft') => request<Draft[]>(`/api/outreach/drafts?status=${status}`),
  createDraft: (d: DraftCreate) => request<Draft>('/api/outreach/drafts', { method: 'POST', body: json(d) }),
  updateDraft: (id: number, d: Partial<Pick<Draft, 'to_email' | 'to_name' | 'subject' | 'body' | 'account_id'>>) =>
    request<Draft>(`/api/outreach/drafts/${id}`, { method: 'PATCH', body: json(d) }),
  deleteDraft: (id: number) => request<void>(`/api/outreach/drafts/${id}`, { method: 'DELETE' }),
  sendDraft: (id: number) => request<Draft>(`/api/outreach/drafts/${id}/send`, { method: 'POST' }),
  suggestions: () => request<Suggestion[]>('/api/outreach/suggestions'),

  // apply assistant
  autofillStatus: () => request<AutofillStatus>('/api/autofill/status'),
  autofill: (appId: number, resume_id?: number | null) =>
    request<{ started: boolean; message: string; warnings: string[] }>(`/api/applications/${appId}/autofill`, {
      method: 'POST',
      body: json({ resume_id: resume_id ?? null }),
    }),
  autofillResult: (appId: number) => request<AutofillResult>(`/api/applications/${appId}/autofill`),
  uploadPdf: (resumeId: number, file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    return request<Resume>(`/api/resumes/${resumeId}/pdf`, { method: 'POST', body: fd })
  },
  compilePdf: (resumeId: number) => request<Resume>(`/api/resumes/${resumeId}/compile`, { method: 'POST' }),
  latexStatus: () => request<{ available: boolean; compiler: string | null }>('/api/resumes/latex/status'),
  downloadPdf: async (resumeId: number, filename: string) => {
    const res = await send(`/api/resumes/${resumeId}/pdf`)
    const url = URL.createObjectURL(await res.blob())
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  },
  deleteAIOutput: (id: number) => request<void>(`/api/ai-outputs/${id}`, { method: 'DELETE' }),

  // your schedule in a calendar app
  calendar: () => request<CalendarInfo>('/api/calendar'),
  calendarOn: (tz: string) => request<CalendarInfo>('/api/calendar', { method: 'POST', body: json({ tz }) }),
  calendarOff: () => request<CalendarInfo>('/api/calendar', { method: 'DELETE' }),

  // notifications on your devices
  notifications: () => request<NotificationsInfo>('/api/notifications'),
  pushSubscribe: (sub: PushSubscriptionJSON, label: string) =>
    request<NotificationsInfo>('/api/notifications/subscribe', {
      method: 'POST',
      body: json({ endpoint: sub.endpoint, keys: sub.keys, label }),
    }),
  pushUnsubscribe: (endpoint: string) =>
    request<NotificationsInfo>('/api/notifications/unsubscribe', { method: 'POST', body: json({ endpoint }) }),
  pushRemoveDevice: (id: number) => request<NotificationsInfo>(`/api/notifications/devices/${id}`, { method: 'DELETE' }),
  pushTest: (endpoint = '') =>
    request<{ sent: number; failed: number; errors: string[] }>('/api/notifications/test', {
      method: 'POST',
      body: json({ endpoint }),
    }),
  notifySettings: (s: NotifySettings) =>
    request<NotificationsInfo>('/api/notifications/settings', { method: 'PUT', body: json(s) }),
  alerts: () => request<AlertInfo[]>('/api/notifications/alerts'),

  // Discover → Rate: your ratings and how each ranking does on them
  ranking: () => request<RankingInfo>('/api/ranking'),
  nextToRate: (skip: number[]) => request<Posting | null>(`/api/ranking/next?skip=${skip.join(',')}`),
  ratePosting: (id: number, label: number | null) =>
    request<Posting>(`/api/jobs/${id}/label`, { method: 'POST', body: json({ label }) }),
  chooseRanker: (ranker: Ranker) => request<RankingInfo>('/api/ranking/ranker', { method: 'PUT', body: json({ ranker }) }),
  prepareMeaning: () => request<RankingInfo>('/api/ranking/meaning', { method: 'POST' }),
  compareProviders: () => request<RankingInfo>('/api/ranking/compare', { method: 'POST' }),
  dismissAlert: (id: number) => request<NotificationsInfo>(`/api/notifications/alerts/${id}/dismiss`, { method: 'POST' }),
  backups: () => request<BackupStatus>('/api/settings/backups'),

  // applications with no reply for a while
  quietApplications: () => request<QuietApplication[]>('/api/applications/quiet'),
  markGhosted: (id: number) => request<ApplicationDetail>(`/api/applications/${id}/ghosted`, { method: 'POST' }),
  snoozeQuiet: (id: number, days = 14) =>
    request<ApplicationDetail>(`/api/applications/${id}/snooze`, { method: 'POST', body: json({ days }) }),
}
