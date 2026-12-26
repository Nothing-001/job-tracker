import { useNavigate } from 'react-router-dom'
import { api } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { glides } from '../../motion'
import { fmtUtc } from '../../util'
import { Row } from '../ui'

/** The open alerts: Gmail needs reconnecting, a backup failed, the AI or a job check failed. Each closes by itself once
 * things work again; Dismiss closes it now (it comes back if the problem is still there). */
export function Problems() {
  const { run } = useAction()
  const nav = useNavigate()
  const { data: alerts, setData: setAlerts } = useLoad(api.alerts, 'quiet')
  if (!alerts?.length) return null
  const dismiss = (id: number) => run(async () => setAlerts((await api.dismissAlert(id)).alerts), id)
  return (
    <div className="card problems" ref={glides}>
      <h2>Needs attention</h2>
      {alerts.map((a) => (
        <Row key={a.id} title={<span className="warn-text">{a.title}</span>}
          actions={
            <>
              {a.url && a.url !== '/settings' && (
                <button className="small" onClick={() => nav(a.url)}>
                  Open
                </button>
              )}
              <button className="ghost small" onClick={() => dismiss(a.id)}>
                Dismiss
              </button>
            </>
          }>
          {a.detail} · since {fmtUtc(a.first_at)}
        </Row>
      ))}
    </div>
  )
}
