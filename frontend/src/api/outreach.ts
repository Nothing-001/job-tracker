import { json, request } from './client'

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
  status: 'draft' | 'sending' | 'sent' | 'failed'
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

export const outreachApi = {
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
}
