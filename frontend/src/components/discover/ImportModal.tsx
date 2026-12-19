import { useState } from 'react'
import type { FormEvent } from 'react'
import { api } from '../../api'
import type { Posting } from '../../api'
import Modal from '../Modal'

export function ImportModal({ onClose, onDone }: { onClose: () => void; onDone: (p: Posting) => void }) {
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [company, setCompany] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onDone(await api.importJob({ url: url || undefined, text: text || undefined, company: company || undefined }))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Import a job" onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <label className="span2">
          Link to the posting
          <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://jobs.lever.co/…" />
          <span className="hint-text">Company careers pages work best. For LinkedIn or Naukri, paste the description below instead.</span>
        </label>
        <label className="span2">
          …or paste the job description
          <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <label>
          Company (optional)
          <input value={company} onChange={(e) => setCompany(e.target.value)} />
        </label>
        {error && <div className="error span2">{error}</div>}
        <div className="actions span2">
          <button type="button" className="ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="primary" disabled={busy || (!url && text.trim().length < 100)}>
            {busy ? 'Reading…' : 'Import'}
          </button>
        </div>
      </form>
    </Modal>
  )
}
