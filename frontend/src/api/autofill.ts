import { get, post } from './client'

export interface AutofillResult {
  /** What the browser window is doing: finding the way to the form, waiting for you (note says for what), or filling each step as you
   * reach it. 'none' until it has opened, 'ended' once it's closed. */
  state: 'none' | 'looking' | 'waiting' | 'filled' | 'ended'
  note: string
  /** It has come to a form that anybody could have made, and asks whether it's the company's: autofillGoOn says yes. */
  asks: boolean
  filled: number
  needs_input: string[]
  left_alone: string[]
  /** The company's own posting, when the job's link led to a page that only lists it. */
  posting_url: string | null
  /** Where you can go on in your own browser: a site the window doesn't open (LinkedIn), or that doesn't let it in. */
  open_url: string | null
  error: string | null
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
  autofillGoOn: (appId: number) => post<AutofillResult>(`/api/applications/${appId}/autofill/go-on`),
}
