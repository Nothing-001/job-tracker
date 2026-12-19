import { json, request } from './client'
import type { Resume } from './resumes'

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

export const aiApi = {
  aiStatus: () => request<AIStatus>('/api/ai/status'),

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

  deleteAIOutput: (id: number) => request<void>(`/api/ai-outputs/${id}`, { method: 'DELETE' }),
}
