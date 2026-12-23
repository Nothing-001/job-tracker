import type { SourcesData } from '../../api'
import { fmtUtc, joined, plural } from '../../util'
import Icon from '../Icon'
import { Figure } from '../ui'

type Run = NonNullable<SourcesData['last_run']>

/** " (20 open, 4 gone, 8 unclear)": what the job-by-job lookups answered, summed over platforms. */
function answered({ answers }: Run['closing']): string {
  const said = (['open', 'gone', 'unclear'] as const)
    .map((k) => [Object.values(answers).reduce((n, a) => n + (a[k] ?? 0), 0), k] as const)
    .filter(([n]) => n)
  return said.length ? ` (${said.map(([n, k]) => `${n} ${k}`).join(', ')})` : ''
}

const duration = (s: number) => (s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`)

/** The last check in numbers. */
export function LastCheck({ last, onManage }: { last: SourcesData['last_run']; onManage: () => void }) {
  return (
    <div className="card">
      <div className="section-head">
        <h2>Last check</h2>
        {last && <span className="muted small-text grow">{fmtUtc(last.ran_at)}, in {duration(last.seconds)}</span>}
        <button className="small" onClick={onManage}>
          <Icon name="settings" size={14} /> Choose sources
        </button>
      </div>
      {last ? <Numbers last={last} /> : <p className="muted">Nothing checked yet. Press Check now.</p>}
    </div>
  )
}

function Numbers({ last }: { last: Run }) {
  const c = last.closing
  const heldBack = new Set([...c.held, ...c.suspect]).size
  return (
    <div className="summary" style={{ marginBottom: 0 }}>
      <Figure name="Sources read" value={last.read}
        note={joined([
          last.failed && `${last.failed} failed`,
          last.no_feed && `${last.no_feed} to check yourself`,
          last.opted_out && `${last.opted_out} opted out`,
        ], 'all of them')} />
      <Figure name="Openings listed" value={last.fetched} />
      <Figure name="New matches added" value={last.added} />
      <Figure name="Taken down" value={c.closed}
        note={joined([
          c.reopened && `${c.reopened} listed again`,
          c.looked_up && `${c.looked_up} looked up${answered(c)}`,
          c.waiting && `${c.waiting} waiting for their site to accept the app again`,
          c.twins && `${c.twins} alert jobs matched to company sites`,
          heldBack && `${plural(heldBack, 'site')} held back after a sudden change`,
        ], 'since the check before')} />
    </div>
  )
}
