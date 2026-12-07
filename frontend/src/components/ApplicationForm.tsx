import { useState } from 'react'
import type { FormEvent } from 'react'
import { ROLE_TYPES, SOURCES, STATUSES, label } from '../api'
import type { ApplicationFields, Resume } from '../api'

const EMPTY: ApplicationFields = {
  company: '',
  role: '',
  role_type: 'sde',
  location: null,
  source: null,
  job_url: null,
  status: 'applied',
  resume_version_id: null,
  applied_on: null,
  deadline: null,
  follow_up_on: null,
  notes: null,
  jd_text: null,
}

// Statuses that mean the application was sent, so it has an applied date.
const SENT: ApplicationFields['status'][] = ['applied', 'oa', 'interviewing', 'offer', 'rejected', 'ghosted']
const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

interface Props {
  initial?: Partial<ApplicationFields>
  resumes: Resume[]
  submitLabel: string
  onSubmit: (v: ApplicationFields) => Promise<void>
  onCancel?: () => void
}

export default function ApplicationForm({ initial, resumes, submitLabel, onSubmit, onCancel }: Props) {
  const isNew = !initial
  // A new application starts with the newest base resume and, once sent, today's date, both shown so you can change
  // them. Nothing is filled in behind your back: a date you clear stays empty ("don't remember").
  const [v, setV] = useState<ApplicationFields>(() => {
    const start = { ...EMPTY, ...initial }
    if (isNew) {
      if (start.applied_on === null && SENT.includes(start.status)) start.applied_on = today()
      const base = resumes.filter((r) => r.parent_id === null).sort((a, b) => b.id - a.id)
      if (start.resume_version_id === null && base.length) start.resume_version_id = base[0].id
    }
    return start
  })
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const set = <K extends keyof ApplicationFields>(k: K, val: ApplicationFields[K]) => setV((p) => ({ ...p, [k]: val }))
  const setStatus = (status: ApplicationFields['status']) =>
    setV((p) => ({
      ...p,
      status,
      applied_on: !isNew ? p.applied_on : SENT.includes(status) ? (p.applied_on ?? today()) : status === 'wishlist' ? null : p.applied_on,
    }))
  const text = (k: keyof ApplicationFields) => ({
    value: (v[k] as string | null) ?? '',
    onChange: (e: { target: { value: string } }) => set(k, (e.target.value || null) as never),
  })

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onSubmit(v)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-grid" onSubmit={submit}>
      <label>
        Company *
        <input value={v.company} onChange={(e) => set('company', e.target.value)} required autoFocus />
      </label>
      <label>
        Role *
        <input value={v.role} onChange={(e) => set('role', e.target.value)} required />
      </label>
      <label>
        Role type
        <select value={v.role_type} onChange={(e) => set('role_type', e.target.value as ApplicationFields['role_type'])}>
          {ROLE_TYPES.map((r) => (
            <option key={r} value={r}>
              {label(r)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Status
        <select value={v.status} onChange={(e) => setStatus(e.target.value as ApplicationFields['status'])}>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Location
        <input {...text('location')} placeholder="Noida, Gurgaon, Bangalore…" />
      </label>
      <label>
        Source / portal
        <select {...text('source')}>
          <option value="">—</option>
          {SOURCES.map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Resume version
        <select
          value={v.resume_version_id ?? ''}
          onChange={(e) => set('resume_version_id', e.target.value ? Number(e.target.value) : null)}
        >
          <option value="">—</option>
          {resumes.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Job URL
        <input type="url" {...text('job_url')} placeholder="https://…" />
      </label>
      <label>
        Applied on
        <input type="date" {...text('applied_on')} />
        {v.status !== 'wishlist' && (
          <span className="hint-text">{v.applied_on ? 'Change it if you applied on another day.' : "Leave empty if you don't remember."}</span>
        )}
      </label>
      <label>
        Deadline
        <input type="date" {...text('deadline')} />
      </label>
      <label>
        Follow up on
        <input type="date" {...text('follow_up_on')} />
      </label>
      <label className="span2">
        Notes
        <textarea rows={3} {...text('notes')} placeholder="Referral contact, JD highlights, CTC…" />
      </label>
      <label className="span2">
        Job description
        <textarea rows={5} {...text('jd_text')} placeholder="Paste the full JD. The AI tools use it for tailoring, cover letters and prep." />
      </label>
      {error && <div className="error span2">{error}</div>}
      <div className="actions span2">
        {onCancel && (
          <button type="button" className="ghost" onClick={onCancel}>
            Cancel
          </button>
        )}
        <button className="primary" disabled={busy}>
          {busy ? 'Saving…' : submitLabel}
        </button>
      </div>
    </form>
  )
}
