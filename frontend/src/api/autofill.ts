import { json, request } from './client'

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

export const autofillApi = {
  // apply assistant
  autofillStatus: () => request<AutofillStatus>('/api/autofill/status'),
  autofill: (appId: number, resume_id?: number | null) =>
    request<{ started: boolean; message: string; warnings: string[] }>(`/api/applications/${appId}/autofill`, {
      method: 'POST',
      body: json({ resume_id: resume_id ?? null }),
    }),
  autofillResult: (appId: number) => request<AutofillResult>(`/api/applications/${appId}/autofill`),
}
