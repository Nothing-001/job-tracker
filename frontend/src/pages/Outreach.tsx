import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { Contact } from '../api'
import Icon from '../components/Icon'
import { ComposeModal } from '../components/outreach/ComposeModal'
import type { ComposeSeed } from '../components/outreach/ComposeModal'
import { ContactModal } from '../components/outreach/ContactModal'
import { ContactTable } from '../components/outreach/ContactTable'
import { DraftList } from '../components/outreach/DraftList'
import { SuggestionList } from '../components/outreach/SuggestionList'
import { EmptyState, PageHeader, Tabs } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { kept, useHere } from '../kept'

type View = 'suggestions' | 'drafts' | 'sent' | 'contacts'

function seedFrom(params: URLSearchParams): ComposeSeed | null {
  const num = (k: string) => (params.get(k) ? Number(params.get(k)) : null)
  if (params.get('reply')) return { kind: 'reply', reply_to_email_id: num('reply') }
  if (params.get('compose')) return { kind: params.get('kind') ?? 'custom', application_id: num('application'), contact_id: num('contact') }
  return null
}

const toWrite = kept('suggestions', api.suggestions)
const allDrafts = kept('drafts', () => api.drafts('all'))
const people = kept('contacts', api.contacts)
const inboxes = kept('inboxes', api.gmailStatus)

export default function Outreach() {
  const { runIf } = useAction()
  const [params, setParams] = useSearchParams()
  const [view, setView] = useHere<View>('view', 'suggestions')
  const { data: suggestions, reload: loadSuggestions } = useLoad(toWrite())
  const { data: drafts, reload: loadDrafts } = useLoad(allDrafts())
  const { data: contacts, reload: loadContacts } = useLoad(people())
  const { data: gmail } = useLoad(inboxes(), 'quiet')
  const { data: apps } = useLoad(api.listApplications, 'quiet')
  const [compose, setCompose] = useState<ComposeSeed | null>(() => seedFrom(params))
  const [editingContact, setEditingContact] = useState<Contact | 'new' | null>(null)

  const load = () => {
    loadSuggestions()
    loadDrafts()
    loadContacts()
  }

  // Deep links (/outreach?reply=<emailId> or ?compose=1&application=..&kind=..&contact=..) open the composer once.
  useEffect(() => {
    if (params.get('reply') || params.get('compose')) setParams({}, { replace: true })
  }, [params, setParams])

  const open = drafts && drafts.filter((d) => d.status === 'draft')
  const sent = drafts && drafts.filter((d) => d.status !== 'draft')

  const removeContact = (c: Contact) =>
    runIf({ title: `Delete ${c.name}?`, message: 'Drafts addressed to them are kept.' }, async () => {
      await api.deleteContact(c.id)
      load()
    })
  const counted = (name: string, things: unknown[] | null) => (things?.length ? `${name} (${things.length})` : name)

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
      {!gmail?.accounts.length && (
        <div className="info-box" style={{ marginBottom: 16 }}>
          Connect Gmail in <Link to="/settings?tab=gmail">Settings → Gmail</Link> to send from your own address. You can still
          write and save drafts.
        </div>
      )}
      <Tabs
        value={view}
        onChange={setView}
        tabs={[
          { k: 'suggestions', label: counted('Suggestions', suggestions) },
          { k: 'drafts', label: counted('Drafts', open) },
          { k: 'sent', label: 'Sent' },
          { k: 'contacts', label: counted('Contacts', contacts) },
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
          accounts={gmail?.accounts ?? []}
          apps={apps ?? []}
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
