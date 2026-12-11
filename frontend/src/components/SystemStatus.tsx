// Settings → Connections: problems that need attention (alerts), and the database backups.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import type { AlertInfo, BackupStatus } from '../api'
import { fmtDateTime } from '../util'
import { useToast } from './Feedback'
import Icon from './Icon'

// The open alerts: Gmail needs reconnecting, a backup failed, the AI or a job check failed. Each closes by
// itself once things work again; Dismiss closes it now (it comes back if the problem is still there).
export function Problems() {
  const toast = useToast()
  const nav = useNavigate()
  const [alerts, setAlerts] = useState<AlertInfo[]>([])

  useEffect(() => {
    api.alerts().then(setAlerts).catch(() => {})
  }, [])

  if (alerts.length === 0) return null
  const dismiss = async (id: number) => {
    try {
      setAlerts((await api.dismissAlert(id)).alerts)
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  return (
    <div className="card problems">
      <h2>Needs attention</h2>
      {alerts.map((a) => (
        <div className="setting-row" key={a.id}>
          <div className="grow">
            <div className="row-title warn-text">{a.title}</div>
            <div className="muted small-text">
              {a.detail} · since {fmtDateTime(a.first_at + 'Z')}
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

const mb = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`

// The daily copy of the database: when it was made, whether it checked out, whether it reached OneDrive.
export function Backups() {
  const [b, setB] = useState<BackupStatus | null>(null)
  useEffect(() => {
    api.backups().then(setB).catch(() => {}) // only the owner's account sees this
  }, [])
  if (!b) return null
  return (
    <div className="card">
      <h2>Backups</h2>
      <div className="setting-row">
        <div className="grow">
          <div className="row-title">
            Daily copy of your data{' '}
            {b.problem ? (
              <span className="tag st-failed">Failing</span>
            ) : b.newest ? (
              <span className="tag st-ok">Checked</span>
            ) : null}
          </div>
          <div className="muted small-text">
            {!b.enabled
              ? 'Backups are off (BACKUP_KEEP is 0, or the database isn’t a SQLite file).'
              : b.newest
                ? `Newest: ${fmtDateTime(b.newest.at)} · ${mb(b.newest.bytes)} · ${b.count} kept in backend\\data\\backups. Each copy is opened and checked as soon as it's made.`
                : 'The first copy is made within a few minutes of the app starting.'}
            {b.mirror && b.newest && (
              <div>{b.mirrored ? 'Also copied to ' : 'Not yet copied to '}{b.mirror}</div>
            )}
            {b.problem && <div className="error-text">{b.problem}</div>}
          </div>
        </div>
        {(b.problem || b.newest) && <Icon name={b.problem ? 'x' : 'check'} />}
      </div>
    </div>
  )
}
