import { api } from '../../api'
import type { Posting } from '../../api'
import { useAction, useForm } from '../../hooks'
import { Box, FormEnd } from '../form'
import Modal from '../Modal'

export function ImportModal({ onClose, onDone }: { onClose: () => void; onDone: (p: Posting) => void }) {
  const { values, field } = useForm({ url: '', text: '', company: '' })
  const { submit, busy, error } = useAction('inline')
  const read = async () => onDone(await api.importJob(values))
  return (
    <Modal title="Import a job" onClose={onClose}>
      <form className="form-grid" onSubmit={submit(read)}>
        <Box label="Link to the posting" wide type="url" {...field('url')} placeholder="https://jobs.lever.co/…"
          hint="Company careers pages work best. For LinkedIn, Naukri and other job boards, paste the description below instead." />
        <Box label="…or paste the job description" wide rows={8} {...field('text')} />
        <Box label="Company (optional)" {...field('company')} />
        <FormEnd busy={busy} error={error} save="Import" saving="Reading…" disabled={!values.url && values.text.trim().length < 100} onCancel={onClose} />
      </form>
    </Modal>
  )
}
