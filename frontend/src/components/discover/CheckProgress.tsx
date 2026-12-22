import type { RefreshStatus } from '../../api'
import { Spinner } from '../ui'

/** How far the check that's running has got. */
export function CheckProgress({ check }: { check: RefreshStatus }) {
  return (
    <div className="card progress-card" role="status">
      <div className="row">
        <Spinner />
        <span className="grow">{check.phase ?? 'Checking'}…</span>
        {!!check.total && (
          <span className="muted small-text">
            {check.done}/{check.total}
          </span>
        )}
      </div>
      {!!check.total && (
        <div className="progress">
          <div style={{ width: `${Math.round(((check.done ?? 0) / check.total) * 100)}%` }} />
        </div>
      )}
      <p className="muted small-text" style={{ margin: '8px 0 0' }}>
        You can leave this page; the check keeps running.
      </p>
    </div>
  )
}
