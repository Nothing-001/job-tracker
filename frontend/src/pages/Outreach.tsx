import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, label } from '../api'
import type { Application, Contact, ContactInput, Draft, DraftCreate, GmailAccount, Suggestion } from '../api'
import { useConfirm, useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { EmptyState, PageHeader, Skeleton, Spinner, Tabs } from '../components/ui'
import { fmtDateTime } from '../util'

type View = 'suggestions' | 'drafts' | 'sent' | 'contacts'
type ComposeSeed = DraftCreate & { draft?: Draft }

function seedFrom(params: URLSearchParams): ComposeSeed | null {
  const num = (k: string) => (params.get(k) ? Number(params.get(k)) : null)
  if (params.get('reply')) return { kind: 'reply', reply_to_email_id: num('reply') }
  if (params.get('compose')) return { kind: params.get('kind') ?? 'custom', application_id: num('application'), contact_id: num('contact') }
  return null
}

export default function Outreach() {
  const toast = useToast()
  const confirm = useConfirm()
  const [params, setParams] = useSearchParams()
  const [view, setView] = useState<View>('suggestions')
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null)
  const [drafts, setDrafts] = useState<Draft[] | null>(null)
  const [contacts, setContacts] = useState<Contact[] | null>(null)
  const [accounts, setAccounts] = useState<GmailAccount[]>([])
  const [apps, setApps] = useState<Application[]>([])
  const [compose, setCompose] = useState<ComposeSeed | null>(() => seedFrom(params))
  const [editingContact, setEditingContact] = useState<Contact | 'new' | null>(null)

  const load = useCallback(() => {
    api.suggestions().then(setSuggestions).catch((e) => toast.error(e.message))
    api.drafts('all').then(setDrafts).catch((e) => toast.error(e.message))
    api.contacts().then(setContacts).catch((e) => toast.error(e.message))
  }, [toast])
  useEffect(() => {
    load()
    api.gmailStatus().then((g) => setAccounts(g.accounts)).catch(() => {})
    api.listApplications().then(setApps).catch(() => {})
  }, [load])

  // Deep links (/outreach?reply=<emailId> or ?compose=1&application=..&kind=..&contact=..) open the composer once.
  useEffect(() => {
    if (params.get('reply') || params.get('compose')) setParams({}, { replace: true })
  }, [params, setParams])

  const open = drafts?.filter((d) => d.status === 'draft') ?? []
  const sent = drafts?.filter((d) => d.status !== 'draft') ?? []

  const removeContact = async (c: Contact) => {
    if (!(await confirm({ title: `Delete ${c.name}?`, message: 'Drafts addressed to them are kept.', confirmLabel: 'Delete', danger: true }))) return
    await api.deleteContact(c.id).catch((e) => toast.error(e.message))
    load()
  }

  return (
    <div className="wide">
      <PageHeader
        title="Outreach"
        subtitle="Follow-ups, thank-yous and referral requests. AI drafts them; nothing is sent until you press Send."
        actions={
          <button className="primary" onClick={() => setCompose({ kind: 'custom' })}>
            <Icon name="edit" /> New email
          </button>
        }
      />
      {accounts.length === 0 && (
        <div className="info-box" style={{ marginBottom: 16 }}>
          Connect Gmail in <Link to="/settings?tab=connections">Settings → Connections</Link> to send from your own address. You can still
          write and save drafts.
        </div>
      )}
      <Tabs
        value={view}
        onChange={setView}
        tabs={[
          { k: 'suggestions', label: `Suggestions${suggestions?.length ? ` (${suggestions.length})` : ''}` },
          { k: 'drafts', label: `Drafts${open.length ? ` (${open.length})` : ''}` },
          { k: 'sent', label: 'Sent' },
          { k: 'contacts', label: `Contacts${contacts?.length ? ` (${contacts.length})` : ''}` },
        ]}
      />

      {view === 'suggestions' &&
        (suggestions === null ? (
          <Skeleton />
        ) : suggestions.length === 0 ? (
          <EmptyState icon="send" title="No follow-ups due">
            Suggestions appear when an application has been quiet for 10+ days, or right after an interview.
          </EmptyState>
        ) : (
          <div className="list">
            {suggestions.map((s) => (
              <div key={`${s.kind}-${s.application_id}`} className="card item">
                <div className="item-main">
                  <div className="item-title">
                    <span className={`tag k-${s.kind}`}>{label(s.kind)}</span>
                    <Link to={`/applications/${s.application_id}`}>
                      {s.company} — {s.role}
                    </Link>
                  </div>
                  <div className="item-sub">
                    {s.reason}
                    {s.contact_name ? ` Contact: ${s.contact_name}.` : ' No contact saved for this company yet.'}
                  </div>
                </div>
                <div className="item-actions">
                  <button className="primary small" onClick={() => setCompose({ kind: s.kind, application_id: s.application_id, contact_id: s.contact_id })}>
                    <Icon name="sparkle" size={14} /> Draft {label(s.kind).toLowerCase()}
                  </button>
                </div>
              </div>
            ))}
          </div>
        ))}

      {view === 'drafts' &&
        (drafts === null ? (
          <Skeleton />
        ) : open.length === 0 ? (
          <EmptyState icon="edit" title="No drafts" />
        ) : (
          <div className="list">
            {open.map((d) => (
              <DraftRow key={d.id} d={d} onOpen={() => setCompose({ draft: d })} />
            ))}
          </div>
        ))}

      {view === 'sent' &&
        (drafts === null ? (
          <Skeleton />
        ) : sent.length === 0 ? (
          <EmptyState icon="send" title="Nothing sent yet" />
        ) : (
          <div className="list">
            {sent.map((d) => (
              <DraftRow key={d.id} d={d} onOpen={() => (d.status === 'failed' ? setCompose({ draft: d }) : undefined)} />
            ))}
          </div>
        ))}

      {view === 'contacts' &&
        (contacts === null ? (
          <Skeleton />
        ) : (
          <div className="card">
            <div className="section-head">
              <h2>Contacts</h2>
              <button className="small" onClick={() => setEditingContact('new')}>
                <Icon name="plus" size={14} /> Add contact
              </button>
            </div>
            {contacts.length === 0 ? (
              <EmptyState icon="users" title="No contacts yet">
                Recruiters who email you are added here automatically. Add referrers and alumni yourself.
              </EmptyState>
            ) : (
              <table className="table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Company</th>
                    <th>Relation</th>
                    <th>Last contacted</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {contacts.map((c) => (
                    <tr key={c.id}>
                      <td>
                        <b>{c.name}</b>
                        <div className="muted small-text">{c.email}</div>
                      </td>
                      <td>
                        {c.company ?? '—'}
                        {c.title && <div className="muted small-text">{c.title}</div>}
                      </td>
                      <td>
                        <span className="tag">{label(c.relation)}</span>
                      </td>
                      <td className="muted">{c.last_contacted_at ? fmtDateTime(c.last_contacted_at + 'Z') : '—'}</td>
                      <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                        <button className="ghost small" onClick={() => setCompose({ kind: c.relation === 'referral' || c.relation === 'alumni' ? 'referral_request' : 'custom', contact_id: c.id })}>
                          <Icon name="mail" size={14} /> Email
                        </button>
                        <button className="ghost small" onClick={() => setEditingContact(c)} aria-label={`Edit ${c.name}`}>
                          <Icon name="edit" size={14} />
                        </button>
                        <button className="ghost small danger" onClick={() => removeContact(c)} aria-label={`Delete ${c.name}`}>
                          <Icon name="trash" size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        ))}

      {compose && (
        <ComposeModal
          seed={compose}
          accounts={accounts}
          apps={apps}
          contacts={contacts ?? []}
          onClose={() => setCompose(null)}
          onChanged={(sentNow) => {
            load()
            if (sentNow) {
              setCompose(null)
              setView('sent')
            }
          }}
        />
      )}
      {editingContact && (
        <ContactModal
          contact={editingContact === 'new' ? null : editingContact}
          onClose={() => setEditingContact(null)}
          onSaved={() => {
            setEditingContact(null)
            load()
          }}
        />
      )}
    </div>
  )
}

function DraftRow({ d, onOpen }: { d: Draft; onOpen: () => void }) {
  return (
    <div className="card item" onClick={onOpen} style={{ cursor: d.status === 'sent' ? 'default' : 'pointer' }}>
      <div className="item-main">
        <div className="item-title">
          <span className={`tag st-${d.status}`}>{d.status === 'draft' ? label(d.kind) : d.status}</span>
          {d.subject}
        </div>
        <div className="item-sub">
          <span>To {d.to_name ? `${d.to_name} <${d.to_email}>` : d.to_email}</span>
          {d.account_email && <span>· from {d.account_email}</span>}
          {d.application_label && <span>· {d.application_label}</span>}
          <span>· {fmtDateTime((d.sent_at ?? d.created_at) + 'Z')}</span>
        </div>
        <div className="item-body muted clamp">{d.body}</div>
        {d.error && <div className="fail-text small-text">{d.error}</div>}
      </div>
    </div>
  )
}

function ComposeModal({
  seed, accounts, apps, contacts, onClose, onChanged,
}: {
  seed: ComposeSeed
  accounts: GmailAccount[]
  apps: Application[]
  contacts: Contact[]
  onClose: () => void
  onChanged: (sent: boolean) => void
}) {
  const toast = useToast()
  const confirm = useConfirm()
  const d0 = seed.draft
  const contact0 = contacts.find((c) => c.id === (d0?.contact_id ?? seed.contact_id))
  const [draft, setDraft] = useState<Draft | undefined>(d0)
  const [kind, setKind] = useState(d0?.kind ?? seed.kind ?? 'custom')
  const [to, setTo] = useState(d0?.to_email ?? contact0?.email ?? '')
  const [toName, setToName] = useState(d0?.to_name ?? contact0?.name ?? '')
  const [subject, setSubject] = useState(d0?.subject ?? '')
  const [body, setBody] = useState(d0?.body ?? '')
  const [appId, setAppId] = useState<number | null>(d0?.application_id ?? seed.application_id ?? null)
  const [chosenAccount, setAccountId] = useState<number | null>(d0?.account_id ?? null)
  // Accounts may still be loading when the composer opens from a link: fall back to the default sender.
  const accountId = chosenAccount ?? accounts.find((a) => a.is_default_sender)?.id ?? accounts[0]?.id ?? null
  const [instructions, setInstructions] = useState('')
  const [busy, setBusy] = useState<'' | 'ai' | 'save' | 'send'>('')
  const replyTo = d0?.reply_to_email_id ?? seed.reply_to_email_id ?? null
  const isReply = !!replyTo

  const base = (): DraftCreate => ({
    kind, to_email: to || null, to_name: toName || null, application_id: appId, account_id: accountId,
    contact_id: d0?.contact_id ?? seed.contact_id ?? null, reply_to_email_id: replyTo,
  })

  const generate = async () => {
    setBusy('ai')
    try {
      const fresh = await api.createDraft({ ...base(), generate: true, instructions: instructions || null })
      if (draft) await api.deleteDraft(draft.id).catch(() => {})
      setDraft(fresh)
      setTo(fresh.to_email)
      setToName(fresh.to_name ?? '')
      setSubject(fresh.subject)
      setBody(fresh.body)
      onChanged(false)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy('')
    }
  }

  const save = async (): Promise<Draft | null> => {
    try {
      const d = draft
        ? await api.updateDraft(draft.id, { to_email: to, to_name: toName || null, subject, body, account_id: accountId })
        : await api.createDraft({ ...base(), subject, body })
      setDraft(d)
      onChanged(false)
      return d
    } catch (e) {
      toast.error((e as Error).message)
      return null
    }
  }

  const sendNow = async () => {
    const from = accounts.find((a) => a.id === accountId)?.email
    if (!from) return toast.error('Connect a Gmail account first (Settings → Connections).')
    const ok = await confirm({
      title: 'Send this email?',
      message: (
        <>
          From <b>{from}</b> to <b>{toName ? `${toName} <${to}>` : to}</b>: “{subject}”. Check for any [bracketed] placeholders first.
        </>
      ),
      confirmLabel: 'Send',
    })
    if (!ok) return
    setBusy('send')
    const d = await save()
    if (d) {
      try {
        await api.sendDraft(d.id)
        toast.success(`Sent to ${to}`)
        onChanged(true)
      } catch (e) {
        toast.error((e as Error).message)
      }
    }
    setBusy('')
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy('save')
    if (await save()) toast.success('Draft saved')
    setBusy('')
  }

  const placeholders = /\[[^\]]{2,40}\]/.test(body)
  return (
    <Modal title={isReply ? 'Reply' : draft ? 'Edit draft' : 'New email'} onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <label>
          Type
          <select value={kind} onChange={(e) => setKind(e.target.value)} disabled={isReply}>
            {['custom', 'follow_up', 'thank_you', 'referral_request', 'reply'].map((k) => (
              <option key={k} value={k}>
                {label(k)}
              </option>
            ))}
          </select>
        </label>
        <label>
          About application
          <select value={appId ?? ''} onChange={(e) => setAppId(e.target.value ? Number(e.target.value) : null)}>
            <option value="">— None —</option>
            {apps.map((a) => (
              <option key={a.id} value={a.id}>
                {a.company} — {a.role}
              </option>
            ))}
          </select>
        </label>
        <label>
          To (email)
          <input type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder={isReply ? 'Filled from the email' : 'name@company.com'} />
        </label>
        <label>
          To (name)
          <input value={toName} onChange={(e) => setToName(e.target.value)} />
        </label>
        <label className="span2">
          From
          <select value={accountId ?? ''} onChange={(e) => setAccountId(e.target.value ? Number(e.target.value) : null)}>
            {accounts.length === 0 && <option value="">No Gmail connected</option>}
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>
                {a.email}
                {a.status !== 'ok' ? ' (needs reconnecting)' : ''}
              </option>
            ))}
          </select>
        </label>
        <div className="span2 info-box" style={{ display: 'flex', gap: 10, alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <label className="grow" style={{ color: 'inherit' }}>
            Anything the AI should mention? (optional)
            <input value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="e.g. mention my RL project; keep it to 3 lines" />
          </label>
          <button type="button" className="primary" onClick={generate} disabled={!!busy || (!to && !isReply && !seed.contact_id)}>
            {busy === 'ai' ? <Spinner /> : <Icon name="sparkle" />} {draft ? 'Rewrite with AI' : 'Write with AI'}
          </button>
        </div>
        <label className="span2">
          Subject
          <input value={subject} onChange={(e) => setSubject(e.target.value)} required />
        </label>
        <label className="span2">
          Message
          <textarea rows={10} value={body} onChange={(e) => setBody(e.target.value)} required />
        </label>
        {placeholders && <div className="warn-box span2">Fill in the [bracketed] placeholders before sending.</div>}
        <div className="actions span2">
          {draft && (
            <button
              type="button"
              className="ghost danger"
              style={{ marginRight: 'auto' }}
              onClick={async () => {
                if (await confirm({ title: 'Delete this draft?', confirmLabel: 'Delete', danger: true })) {
                  await api.deleteDraft(draft.id).catch((e) => toast.error(e.message))
                  onChanged(false)
                  onClose()
                }
              }}
            >
              Delete draft
            </button>
          )}
          <button type="button" className="ghost" onClick={onClose}>
            Close
          </button>
          <button disabled={!!busy || !subject || !body || !to}>{busy === 'save' ? 'Saving…' : 'Save draft'}</button>
          <button type="button" className="primary" onClick={sendNow} disabled={!!busy || !subject || !body || !to || placeholders}>
            {busy === 'send' ? <Spinner /> : <Icon name="send" />} Send
          </button>
        </div>
      </form>
    </Modal>
  )
}

const EMPTY_CONTACT: ContactInput = { name: '', email: '', company: null, title: null, relation: 'recruiter', linkedin_url: null, notes: null }

function ContactModal({ contact, onClose, onSaved }: { contact: Contact | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [c, setC] = useState<ContactInput>(contact ? { ...contact } : EMPTY_CONTACT)
  const [error, setError] = useState<string | null>(null)
  const set = (k: keyof ContactInput) => (e: { target: { value: string } }) => setC((p) => ({ ...p, [k]: e.target.value || (k === 'name' || k === 'email' || k === 'relation' ? '' : null) }))
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    try {
      if (contact) await api.updateContact(contact.id, c)
      else await api.createContact(c)
      toast.success(contact ? 'Contact updated' : 'Contact added')
      onSaved()
    } catch (err) {
      setError((err as Error).message)
    }
  }
  return (
    <Modal title={contact ? `Edit ${contact.name}` : 'Add contact'} onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <label>
          Name *
          <input value={c.name} onChange={set('name')} required autoFocus />
        </label>
        <label>
          Email *
          <input type="email" value={c.email} onChange={set('email')} required />
        </label>
        <label>
          Company
          <input value={c.company ?? ''} onChange={set('company')} />
        </label>
        <label>
          Title
          <input value={c.title ?? ''} onChange={set('title')} placeholder="Recruiter, SDE II, …" />
        </label>
        <label>
          Relation
          <select value={c.relation} onChange={set('relation')}>
            {['recruiter', 'referral', 'alumni', 'hiring_manager', 'other'].map((r) => (
              <option key={r} value={r}>
                {label(r)}
              </option>
            ))}
          </select>
        </label>
        <label>
          LinkedIn
          <input type="url" value={c.linkedin_url ?? ''} onChange={set('linkedin_url')} placeholder="https://linkedin.com/in/…" />
        </label>
        <label className="span2">
          Notes
          <textarea rows={3} value={c.notes ?? ''} onChange={set('notes')} />
        </label>
        {error && <div className="error span2">{error}</div>}
        <div className="actions span2">
          <button type="button" className="ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="primary">Save</button>
        </div>
      </form>
    </Modal>
  )
}
