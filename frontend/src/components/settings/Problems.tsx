import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api'
import type { AlertInfo } from '../../api'
import { useAction } from '../../hooks'
import { fmtUtc } from '../../util'

// The open alerts: Gmail needs reconnecting, a backup failed, the AI or a job check failed. Each closes by
// itself once things work again; Dismiss closes it now (it comes back if the problem is still there).
export function Problems() {
  const { run } = useAction()
  const nav = useNavigate()
  const [alerts, setAlerts] = useState<AlertInfo[]>([])

  useEffect(() => {
    api.alerts().then(setAlerts).catch(() => {})
  }, [])

  if (alerts.length === 0) return null
  const dismiss = (id: number) => run(async () => setAlerts((await api.dismissAlert(id)).alerts), id)
  return (
    <div className="card problems">
      <h2>Needs attention</h2>
      {alerts.map((a) => (
        <div className="setting-row" key={a.id}>
          <div className="grow">
            <div className="row-title warn-text">{a.title}</div>
            <div className="muted small-text">
              {a.detail} · since {fmtUtc(a.first_at)}
            </div>
          </div>
          <div className="head-actions">
            {a.url && !a.url.startsWith('/settings') && (
              <button className="small" onClick={() => nav(a.url)}>
                Open
              </button>
            )}
            <button className="ghost small" onClick={() => dismiss(a.id)}>
              Dismiss
            </button>
          </div>
        </div>
      ))}
    </div>
  )
}
