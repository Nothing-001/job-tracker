import { api } from '../../api'
import type { Contact, ContactInput } from '../../api'
import { orNull, useAction, useForm } from '../../hooks'
import { useToast } from '../Feedback'
import { Box, Choice, FormEnd } from '../form'
import Modal from '../Modal'

const EMPTY_CONTACT: ContactInput = { name: '', email: '', company: null, title: null, relation: 'recruiter', linkedin_url: null, notes: null }
const RELATIONS = ['recruiter', 'referral', 'alumni', 'hiring_manager', 'other']

export function ContactModal({ contact, onClose, onSaved }: { contact: Contact | null; onClose: () => void; onSaved: () => void }) {
  const toast = useToast()
  const { values, field } = useForm<ContactInput>(contact ?? EMPTY_CONTACT)
  const { submit, busy, error } = useAction('inline')
  const save = async () => {
    if (contact) await api.updateContact(contact.id, values)
    else await api.createContact(values)
    toast.success(contact ? 'Contact updated' : 'Contact added')
    onSaved()
  }
  return (
    <Modal title={contact ? `Edit ${contact.name}` : 'Add contact'} onClose={onClose}>
      <form className="form-grid" onSubmit={submit(save)}>
        <Box label="Name *" {...field('name')} required autoFocus />
        <Box label="Email *" type="email" {...field('email')} required />
        <Box label="Company" {...field('company', orNull)} />
        <Box label="Title" {...field('title', orNull)} placeholder="Recruiter, SDE II, …" />
        <Choice label="Relation" of={RELATIONS} {...field('relation')} />
        <Box label="LinkedIn" type="url" {...field('linkedin_url', orNull)} placeholder="https://linkedin.com/in/…" />
        <Box label="Notes" wide rows={3} {...field('notes', orNull)} />
        <FormEnd busy={busy} error={error} onCancel={onClose} />
      </form>
    </Modal>
  )
}
