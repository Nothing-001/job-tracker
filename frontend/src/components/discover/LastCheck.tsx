import type { SourcesData } from '../../api'
import Icon from '../Icon'

/** The last check in numbers. */
export function LastCheck({ last, planned, onManage }: { last: SourcesData['last_run']; planned: number; onManage: () => void }) {
  // "(20 open, 4 gone, 8 unclear)": what the job-by-job lookups answered, summed over platforms
  const answered = (a?: Record<string, { open?: number; gone?: number; unclear?: number }>) => {
    if (!a) return ''
    const sum = (k: 'open' | 'gone' | 'unclear') => Object.values(a).reduce((n, x) => n + (x[k] ?? 0), 0)
    const parts = [sum('open') && `${sum('open')} open`, sum('gone') && `${sum('gone')} gone`, sum('unclear') && `${sum('unclear')} unclear`]
    const text = parts.filter(Boolean).join(', ')
    return text ? ` (${text})` : ''
  }
  const heldBack = (c: { held?: string[]; suspect?: string[] }) => {
    const n = new Set([...(c.held ?? []), ...(c.suspect ?? [])]).size
    return n ? `${n} ${n === 1 ? 'site' : 'sites'} held back after a sudden change` : ''
  }
  return (
    <div className="card">
      <div className="section-head">
        <h2>Last check</h2>
        <button className="small" onClick={onManage}>
          <Icon name="settings" size={14} /> Choose sources
        </button>
      </div>
      {last ? (
        <div className="summary" style={{ marginBottom: 0 }}>
          <div className="card">
            <span className="label">Sources read</span>
            <span className="summary-v">{last.read ?? planned}</span>
            {last.read !== undefined && (
              <span className="muted small-text">
                {[last.failed ? `${last.failed} failed${last.bot_checks ? ` (${last.bot_checks} at a bot check)` : ''}` : '', last.no_feed ? `${last.no_feed} to check yourself` : '', last.opted_out ? `${last.opted_out} opted out` : '']
                  .filter(Boolean)
                  .join(' · ') || 'all of them'}
              </span>
            )}
          </div>
          <div className="card">
            <span className="label">Openings listed</span>
            <span className="summary-v">{last.fetched}</span>
          </div>
          <div className="card">
            <span className="label">New matches added</span>
            <span className="summary-v">{last.added}</span>
          </div>
          {last.closing && (
            <div className="card">
              <span className="label">Taken down</span>
              <span className="summary-v">{last.closing.closed}</span>
              <span className="muted small-text">
                {[
                  last.closing.reopened ? `${last.closing.reopened} listed again` : '',
                  last.closing.looked_up ? `${last.closing.looked_up} looked up${answered(last.closing.answers)}` : '',
                  last.closing.waiting ? `${last.closing.waiting} waiting for their site to accept the app again` : '',
                  last.closing.twins ? `${last.closing.twins} alert jobs matched to company sites` : '',
                  heldBack(last.closing),
                ].filter(Boolean).join(' · ') || 'since the check before'}
              </span>
            </div>
          )}
          <div className="card">
            <span className="label">Took</span>
            <span className="summary-v">{Math.round(last.seconds)}s</span>
          </div>
        </div>
      ) : (
        <p className="muted">Nothing checked yet. Press Check now.</p>
      )}
    </div>
  )
}
