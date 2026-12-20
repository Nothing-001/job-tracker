import { json, request } from './client'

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
  waiting: number // new emails left for the next sync (a backlog is read a sync at a time, oldest first)
  errors: string[]
}

const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** What one inbox's sync did, in one line. */
export function syncSummary(r: SyncResult): string {
  const parts = [plural(r.new, 'new email')]
  if (r.updated) parts.push(plural(r.updated, 'update'))
  if (r.created) parts.push(plural(r.created, 'new application'))
  if (r.waiting) parts.push(`${r.waiting} more on the next sync`)
  return `${r.account}: ${parts.join(' · ')}`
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

export const gmailApi = {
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
}
