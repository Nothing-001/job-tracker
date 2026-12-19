import { json, request } from './client'
import type { Outcome, RoleType, RoundType, Status } from './labels'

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

export interface QuietApplication {
  id: number
  company: string
  role: string
  status: Status
  last_news: string
  days: number
}

export const applicationsApi = {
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

  analytics: () => request<Analytics>('/api/analytics'),

  // applications with no reply for a while
  quietApplications: () => request<QuietApplication[]>('/api/applications/quiet'),
  markGhosted: (id: number) => request<ApplicationDetail>(`/api/applications/${id}/ghosted`, { method: 'POST' }),
  snoozeQuiet: (id: number, days = 14) =>
    request<ApplicationDetail>(`/api/applications/${id}/snooze`, { method: 'POST', body: json({ days }) }),
}
