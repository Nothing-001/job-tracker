import { useState } from 'react'
import { api, label } from '../../api'
import type { Contact, ContactInput } from '../../api'
import { useAction } from '../../hooks'
import { useToast } from '../Feedback'
import Modal from '../Modal'

const EMPTY_CONTACT: ContactInput = { name: '', email: '', company: null, title: null, relation: 'recruiter', linkedin_url: null, notes: null }

export function ContactModal({ contact, onClose, onSaved }: { contact: Contact | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const [c, setC] = useState<ContactInput>(contact ? { ...contact } : EMPTY_CONTACT)
  const { submit, busy, error } = useAction('inline')
  const set = (k: keyof ContactInput) => (e: { target: { value: string } }) => setC((p) => ({ ...p, [k]: e.target.value || (k === 'name' || k === 'email' || k === 'relation' ? '' : null) }))
  const save = async () => {
    if (contact) await api.updateContact(contact.id, c)
    else await api.createContact(c)
    toast.success(contact ? 'Contact updated' : 'Contact added')
    onSaved()
  }
  return (
    <Modal title={contact ? `Edit ${contact.name}` : 'Add contact'} onClose={onClose}>
      <form className="form-grid" onSubmit={submit(save)}>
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
          <button className="primary" disabled={busy}>
            {busy ? 'Saving…' : 'Save'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
