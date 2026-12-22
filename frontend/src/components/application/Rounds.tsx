import { useState } from 'react'
import { api, label } from '../../api'
import type { ApplicationDetail } from '../../api'
import { useAction } from '../../hooks'
import { fmtDateTime } from '../../util'
import { useConfirm } from '../Feedback'
import Icon from '../Icon'
import RoundEditor from './RoundEditor'
import type { RoundDraft } from './RoundEditor'

/** The interview rounds of one application: each opens to edit in place. */
export function Rounds({ app, onChanged }: { app: ApplicationDetail; onChanged: () => void }) {
  const confirm = useConfirm()
  const { run } = useAction()
  const [addingRound, setAddingRound] = useState(false)
  const [editingRound, setEditingRound] = useState<number | null>(null)
  const addRound = async (d: RoundDraft) => {
    await api.addRound(app.id, d)
    setAddingRound(false)
    onChanged()
  }
  const saveRound = (roundId: number) => async (d: RoundDraft) => {
    await api.updateRound(roundId, d)
    setEditingRound(null)
    onChanged()
  }
  const deleteRound = (roundId: number) => async () => {
    if (!(await confirm({ title: 'Delete this round?', confirmLabel: 'Delete', danger: true }))) return
    await run(() => api.deleteRound(roundId))
    setEditingRound(null)
    onChanged()
  }

  return (
    <div className="card">
      <div className="section-head">
        <h2>Rounds</h2>
        {!addingRound && (
          <button className="primary small" onClick={() => setAddingRound(true)}>
            <Icon name="plus" size={14} /> Add round
          </button>
        )}
      </div>
      {addingRound && <RoundEditor onSave={addRound} onCancel={() => setAddingRound(false)} />}
      {app.rounds.length === 0 && !addingRound && (
        <p className="muted">No rounds yet. Log the OA or first interview here; the status moves forward on its own.</p>
      )}
      <ol className="rounds">
        {app.rounds.map((r) =>
          editingRound === r.id ? (
            <li key={r.id}>
              <RoundEditor initial={r} onSave={saveRound(r.id)} onCancel={() => setEditingRound(null)} onDelete={deleteRound(r.id)} />
            </li>
          ) : (
            <li
              key={r.id}
              className="round"
              tabIndex={0}
              onClick={() => setEditingRound(r.id)}
              onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), setEditingRound(r.id))}
            >
              <div className="round-top">
                <strong>{r.title || label(r.round_type)}</strong>
                {r.title && <span className="tag">{label(r.round_type)}</span>}
                <span className={`tag o-${r.outcome}`}>{label(r.outcome)}</span>
                <span className="muted right">{fmtDateTime(r.scheduled_at)}</span>
              </div>
              {r.struggled_topics.length > 0 && (
                <div className="topics">
                  {r.struggled_topics.map((t) => (
                    <span key={t} className="topic">
                      {t}
                    </span>
                  ))}
                </div>
              )}
              {r.questions && <pre className="questions">{r.questions}</pre>}
              {r.notes && <p className="muted small-text">{r.notes}</p>}
            </li>
          ),
        )}
      </ol>
    </div>
  )
}
