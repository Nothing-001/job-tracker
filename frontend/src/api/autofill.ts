import { get, post } from './client'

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
  autofillStatus: () => get<AutofillStatus>('/api/autofill/status'),
  autofill: (appId: number, resume_id: number | null) =>
    post<{ started: boolean; message: string; warnings: string[] }>(`/api/applications/${appId}/autofill`, { resume_id }),
  autofillResult: (appId: number) => get<AutofillResult>(`/api/applications/${appId}/autofill`),
}
