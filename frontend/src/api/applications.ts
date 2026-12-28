import { del, get, patch, post, query } from './client'
import type { Outcome, RoleType, RoundType, Status } from './labels'

export interface RoundFields {
  round_type: RoundType
  title: string | null
  scheduled_at: string | null
  outcome: Outcome
  struggled_topics: string[]
  questions: string | null
  notes: string | null
}
export interface Round extends RoundFields {
  id: number
  application_id: number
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
  /** Its link opens a form that anybody can make, and only a listing says that it's the company's. */
  unproven_form: boolean
  /** The window that fills in its form is open. */
  filling: boolean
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

export interface QuietApplication {
  id: number
  company: string
  role: string
  status: Status
  last_news: string
  days: number
}

export const applicationsApi = {
  listApplications: (which: { q?: string; role_type?: string } = {}) => get<Application[]>(`/api/applications${query(which)}`),
  getApplication: (id: number) => get<ApplicationDetail>(`/api/applications/${id}`),
  createApplication: (body: Partial<ApplicationFields>) => post<Application>('/api/applications', body),
  updateApplication: (id: number, body: Partial<ApplicationFields>) => patch<ApplicationDetail>(`/api/applications/${id}`, body),
  deleteApplication: (id: number) => del<void>(`/api/applications/${id}`),

  /** Those still ahead of you: no outcome yet, and the application isn't over. */
  roundsAhead: () => get<RoundWithApp[]>('/api/rounds'),
  addRound: (appId: number, body: RoundFields) => post<Round>(`/api/applications/${appId}/rounds`, body),
  updateRound: (id: number, body: Partial<RoundFields>) => patch<Round>(`/api/rounds/${id}`, body),
  deleteRound: (id: number) => del<void>(`/api/rounds/${id}`),

  analytics: () => get<Analytics>('/api/analytics'),

  // applications with no reply for a while
  quietApplications: () => get<QuietApplication[]>('/api/applications/quiet'),
  markGhosted: (id: number) => post<ApplicationDetail>(`/api/applications/${id}/ghosted`),
  snoozeQuiet: (id: number, days = 14) => post<ApplicationDetail>(`/api/applications/${id}/snooze`, { days }),
}
