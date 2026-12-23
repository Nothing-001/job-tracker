import { del, get, patch, post, put } from './client'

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
  contacts: () => get<Contact[]>('/api/contacts'),
  createContact: (c: ContactInput) => post<Contact>('/api/contacts', c),
  updateContact: (id: number, c: ContactInput) => put<Contact>(`/api/contacts/${id}`, c),
  deleteContact: (id: number) => del<void>(`/api/contacts/${id}`),
  drafts: (status: 'draft' | 'sent' | 'failed' | 'all' = 'draft') => get<Draft[]>(`/api/outreach/drafts?status=${status}`),
  createDraft: (d: DraftCreate) => post<Draft>('/api/outreach/drafts', d),
  updateDraft: (id: number, d: Partial<Pick<Draft, 'to_email' | 'to_name' | 'subject' | 'body' | 'account_id'>>) =>
    patch<Draft>(`/api/outreach/drafts/${id}`, d),
  deleteDraft: (id: number) => del<void>(`/api/outreach/drafts/${id}`),
  sendDraft: (id: number) => post<Draft>(`/api/outreach/drafts/${id}/send`),
  suggestions: () => get<Suggestion[]>('/api/outreach/suggestions'),
}
