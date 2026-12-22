import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { Application, Contact, GmailAccount } from '../api'
import { useConfirm } from '../components/Feedback'
import Icon from '../components/Icon'
import { ComposeModal } from '../components/outreach/ComposeModal'
import type { ComposeSeed } from '../components/outreach/ComposeModal'
import { ContactModal } from '../components/outreach/ContactModal'
import { ContactTable } from '../components/outreach/ContactTable'
import { DraftList } from '../components/outreach/DraftList'
import { SuggestionList } from '../components/outreach/SuggestionList'
import { EmptyState, PageHeader, Tabs } from '../components/ui'
import { useAction, useLoad } from '../hooks'

type View = 'suggestions' | 'drafts' | 'sent' | 'contacts'

function seedFrom(params: URLSearchParams): ComposeSeed | null {
  const num = (k: string) => (params.get(k) ? Number(params.get(k)) : null)
  if (params.get('reply')) return { kind: 'reply', reply_to_email_id: num('reply') }
  if (params.get('compose')) return { kind: params.get('kind') ?? 'custom', application_id: num('application'), contact_id: num('contact') }
  return null
}

const allDrafts = () => api.drafts('all')

export default function Outreach() {
  const { run } = useAction()
  const confirm = useConfirm()
  const [params, setParams] = useSearchParams()
  const [view, setView] = useState<View>('suggestions')
  const { data: suggestions, reload: loadSuggestions } = useLoad(api.suggestions)
  const { data: drafts, reload: loadDrafts } = useLoad(allDrafts)
  const { data: contacts, reload: loadContacts } = useLoad(api.contacts)
  const [accounts, setAccounts] = useState<GmailAccount[]>([])
  const [apps, setApps] = useState<Application[]>([])
  const [compose, setCompose] = useState<ComposeSeed | null>(() => seedFrom(params))
  const [editingContact, setEditingContact] = useState<Contact | 'new' | null>(null)

  const load = () => {
    loadSuggestions()
    loadDrafts()
    loadContacts()
  }
  useEffect(() => {
    api.gmailStatus().then((g) => setAccounts(g.accounts)).catch(() => {})
    api.listApplications().then(setApps).catch(() => {})
  }, [])

  // Deep links (/outreach?reply=<emailId> or ?compose=1&application=..&kind=..&contact=..) open the composer once.
  useEffect(() => {
    if (params.get('reply') || params.get('compose')) setParams({}, { replace: true })
  }, [params, setParams])

  const open = drafts && drafts.filter((d) => d.status === 'draft')
  const sent = drafts && drafts.filter((d) => d.status !== 'draft')

  const removeContact = async (c: Contact) => {
    if (!(await confirm({ title: `Delete ${c.name}?`, message: 'Drafts addressed to them are kept.', confirmLabel: 'Delete', danger: true }))) return
    run(async () => {
      await api.deleteContact(c.id)
      load()
    }, c.id)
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
          { k: 'drafts', label: `Drafts${open?.length ? ` (${open.length})` : ''}` },
          { k: 'sent', label: 'Sent' },
          { k: 'contacts', label: `Contacts${contacts?.length ? ` (${contacts.length})` : ''}` },
        ]}
      />

      {view === 'suggestions' && <SuggestionList suggestions={suggestions} onCompose={setCompose} />}
      {view === 'drafts' && (
        <DraftList drafts={open} empty={<EmptyState icon="edit" title="No drafts" />} onOpen={(d) => setCompose({ draft: d })} />
      )}
      {view === 'sent' && (
        <DraftList
          drafts={sent}
          empty={<EmptyState icon="send" title="Nothing sent yet" />}
          onOpen={(d) => d.status === 'failed' && setCompose({ draft: d })}
        />
      )}
      {view === 'contacts' && <ContactTable contacts={contacts} onEdit={setEditingContact} onDelete={removeContact} onCompose={setCompose} />}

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
