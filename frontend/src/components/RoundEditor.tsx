import { useState } from 'react'
import type { FormEvent } from 'react'
import { OUTCOMES, ROUND_TYPES, label } from '../api'
import type { Outcome, Round, RoundType } from '../api'
import { toLocalInput } from '../util'

export interface RoundDraft {
  round_type: RoundType
  title: string | null
  scheduled_at: string | null
  outcome: Outcome
  struggled_topics: string[]
  questions: string | null
  notes: string | null
}

const blank: RoundDraft = {
  round_type: 'dsa',
  title: null,
  scheduled_at: null,
  outcome: 'pending',
  struggled_topics: [],
  questions: null,
  notes: null,
}

interface Props {
  initial?: Round
  onSave: (d: RoundDraft) => Promise<void>
  onCancel: () => void
  onDelete?: () => Promise<void>
}

export default function RoundEditor({ initial, onSave, onCancel, onDelete }: Props) {
  const [d, setD] = useState<RoundDraft>(initial ? { ...blank, ...initial } : blank)
  const [topics, setTopics] = useState((initial?.struggled_topics ?? []).join(', '))
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const set = <K extends keyof RoundDraft>(k: K, v: RoundDraft[K]) => setD((p) => ({ ...p, [k]: v }))

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await onSave({
        ...d,
        struggled_topics: topics
          .split(',')
          .map((t) => t.trim())
          .filter(Boolean),
      })
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <form className="form-grid round-editor" onSubmit={submit}>
      <label>
        Round type
        <select value={d.round_type} onChange={(e) => set('round_type', e.target.value as RoundType)}>
          {ROUND_TYPES.map((r) => (
            <option key={r} value={r}>
              {label(r)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Title
        <input value={d.title ?? ''} onChange={(e) => set('title', e.target.value || null)} placeholder="Technical round 2" />
      </label>
      <label>
        Scheduled
        <input
          type="datetime-local"
          value={toLocalInput(d.scheduled_at)}
          onChange={(e) => set('scheduled_at', e.target.value || null)}
        />
      </label>
      <label>
        Outcome
        <select value={d.outcome} onChange={(e) => set('outcome', e.target.value as Outcome)}>
          {OUTCOMES.map((o) => (
            <option key={o} value={o}>
              {label(o)}
            </option>
          ))}
        </select>
      </label>
      <label className="span2">
        Struggled with (comma-separated)
        <input value={topics} onChange={(e) => setTopics(e.target.value)} placeholder="dp, os paging, star story on conflict" />
      </label>
      <label className="span2">
        Questions asked
        <textarea rows={3} value={d.questions ?? ''} onChange={(e) => set('questions', e.target.value || null)} />
      </label>
      <label className="span2">
        Notes
        <textarea rows={2} value={d.notes ?? ''} onChange={(e) => set('notes', e.target.value || null)} />
      </label>
      {error && <div className="error span2">{error}</div>}
      <div className="actions span2">
        {onDelete && (
          <button type="button" className="danger ghost" onClick={onDelete} style={{ marginRight: 'auto' }}>
            Delete round
          </button>
        )}
        <button type="button" className="ghost" onClick={onCancel}>
          Cancel
        </button>
        <button className="primary" disabled={busy}>
          {initial ? 'Save' : 'Add round'}
        </button>
      </div>
    </form>
  )
}
