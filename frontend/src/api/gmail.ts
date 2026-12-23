import { plural } from '../util'
import { del, get, patch, post, query } from './client'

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
  gmailStatus: () => get<GmailStatus>('/api/gmail/status'),
  // Google sends the browser back to the address the connection started from (the app, or the dev server).
  gmailConnect: () => get<{ url: string }>(`/api/gmail/connect?return_to=${encodeURIComponent(window.location.origin)}`),
  gmailSync: (id: number) => post<SyncResult>(`/api/gmail/accounts/${id}/sync`),
  gmailSetDefault: (id: number) => patch<GmailAccount>(`/api/gmail/accounts/${id}`, { is_default_sender: true }),
  gmailDisconnect: (id: number) => del<void>(`/api/gmail/accounts/${id}`),
  emails: (which: { category?: string; include_other?: boolean; application_id?: number } = {}) => get<InboxEmail[]>(`/api/emails${query(which)}`),
  updateEmail: (id: number, body: { application_id?: number | null; ignored?: boolean }) => patch<InboxEmail>(`/api/emails/${id}`, body),
}
