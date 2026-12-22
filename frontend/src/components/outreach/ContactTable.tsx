import { label } from '../../api'
import type { Contact } from '../../api'
import { fmtUtc } from '../../util'
import Icon from '../Icon'
import { EmptyState, Skeleton } from '../ui'
import type { ComposeSeed } from './ComposeModal'

interface Props {
  contacts: Contact[] | null
  onEdit: (c: Contact | 'new') => void
  onDelete: (c: Contact) => void
  onCompose: (seed: ComposeSeed) => void
}

export function ContactTable({ contacts, onEdit, onDelete, onCompose }: Props) {
  if (contacts === null) return <Skeleton />
  return (
    <div className="card">
      <div className="section-head">
        <h2>Contacts</h2>
        <button className="small" onClick={() => onEdit('new')}>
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
                <td className="muted">{c.last_contacted_at ? fmtUtc(c.last_contacted_at) : '—'}</td>
                <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                  <button className="ghost small" onClick={() => onCompose({ kind: c.relation === 'referral' || c.relation === 'alumni' ? 'referral_request' : 'custom', contact_id: c.id })}>
                    <Icon name="mail" size={14} /> Email
                  </button>
                  <button className="ghost small" onClick={() => onEdit(c)} aria-label={`Edit ${c.name}`}>
                    <Icon name="edit" size={14} />
                  </button>
                  <button className="ghost small danger" onClick={() => onDelete(c)} aria-label={`Delete ${c.name}`}>
                    <Icon name="trash" size={14} />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}
