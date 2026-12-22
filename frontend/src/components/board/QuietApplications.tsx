import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, label } from '../../api'
import type { Application, QuietApplication } from '../../api'
import { useAction } from '../../hooks'
import Modal from '../Modal'

/** "Looks ghosted?": applications with no news for weeks, to mark ghosted or leave for two more weeks. */
export function QuietApplications({ apps, onGhosted }: { apps: Application[]; onGhosted: () => void }) {
  const { run } = useAction()
  const [quiet, setQuiet] = useState<QuietApplication[]>([])
  const [reviewing, setReviewing] = useState(false)
  useEffect(() => {
    api.quietApplications().then(setQuiet).catch(() => {})
  }, [apps])

  const settleQuiet = (id: number, ghosted: boolean) =>
    run(async () => {
      if (ghosted) await api.markGhosted(id)
      else await api.snoozeQuiet(id)
      const left = quiet.filter((q) => q.id !== id)
      setQuiet(left)
      if (left.length === 0) setReviewing(false)
      if (ghosted) onGhosted()
    }, `quiet${id}`)

  return (
    <>
      {quiet.length > 0 && (
        <div className="quiet-strip">
          <span>
            {quiet.length === 1 ? '1 application has' : `${quiet.length} applications have`} had no reply for{' '}
            {Math.min(...quiet.map((q) => q.days))}+ days.
          </span>
          <button className="small" onClick={() => setReviewing(true)}>
            Review
          </button>
        </div>
      )}
      {reviewing && (
        <Modal title="No reply for a while" onClose={() => setReviewing(false)}>
          <p className="muted small-text" style={{ marginTop: 0 }}>
            Still waiting on these. Mark one ghosted to move it to Closed, or press Not yet to be asked again in two weeks.
          </p>
          {quiet.map((q) => (
            <div className="setting-row" key={q.id}>
              <div className="grow">
                <div className="row-title">
                  <Link to={`/applications/${q.id}`}>{q.company}</Link> · {q.role}
                </div>
                <div className="muted small-text">
                  {label(q.status)} · last news {q.days} days ago
                </div>
              </div>
              <div className="head-actions">
                <button className="small" onClick={() => settleQuiet(q.id, true)}>
                  Mark ghosted
                </button>
                <button className="ghost small" onClick={() => settleQuiet(q.id, false)}>
                  Not yet
                </button>
              </div>
            </div>
          ))}
        </Modal>
      )}
    </>
  )
}
