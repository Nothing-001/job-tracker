import { useEffect, useState } from 'react'
import { api } from '../../api'
import type { RegistryEntry, RegistryStatus, SourceRegistry as Registry } from '../../api'
import { ago, safeHref } from '../../util'
import Icon from '../Icon'
import { Skeleton } from '../ui'
import { ExternalLink } from '../ExternalLink'

const TONE: Partial<Record<RegistryStatus, string>> = {
  working: 'st-ok',
  partial: 'st-warn',
  failing: 'st-error',
  blocked: 'st-error',
}

function stats(e: RegistryEntry): string {
  const parts = [
    e.sources > 1 ? `${e.sources} in use` : '',
    e.jobs ? `${e.jobs} jobs found` : '',
    e.also_listed ? `${e.also_listed} also listed here` : '',
    e.last_ok_at ? `worked ${ago(e.last_ok_at + 'Z')}` : '',
    e.error_rate !== null && e.error_rate > 0 ? `${Math.round(e.error_rate * 100)}% of recent checks failed` : '',
  ]
  return parts.filter(Boolean).join(' · ')
}

/** Every source the app knows of, read or not: how it's read, its status and numbers, cost, and why some aren't read. */
export function SourceRegistry() {
  const [data, setData] = useState<Registry | null>(null)
  const [error, setError] = useState('')
  const [group, setGroup] = useState<string>('all')
  useEffect(() => {
    api.sourceRegistry().then(setData).catch((e: Error) => setError(e.message))
  }, [])
  if (error) return <div className="card"><h2>Every source</h2><p className="fail-text">{error}</p></div>
  if (!data) return <div className="card"><Skeleton rows={4} /></div>
  const shown = data.entries.filter((e) => group === 'all' || e.group === group)
  const reading = data.entries.filter((e) => ['working', 'partial', 'failing', 'blocked', 'waiting'].includes(e.status)).length
  return (
    <div className="card">
      <div className="section-head">
        <h2>Every source ({data.entries.length})</h2>
        <span className="muted small-text">{reading} in use</span>
      </div>
      <p className="muted" style={{ marginTop: 0 }}>
        Every place jobs could come from, including the ones the app doesn't read and why. Sites whose terms forbid automated
        reading reach you through their job-alert emails instead.
      </p>
      <div className="filter-row">
        {[['all', 'All'], ...Object.entries(data.groups)].map(([id, name]) => (
          <button key={id} className={`filter ${group === id ? 'on' : ''}`} onClick={() => setGroup(id)}>
            {name}
          </button>
        ))}
      </div>
      <table className="table">
        <thead>
          <tr>
            <th>Source</th>
            <th>How it's read</th>
            <th>Status</th>
            <th>Cost</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((e) => (
            <tr key={e.id}>
              <td>
                <div style={{ fontWeight: 600 }}>
                  {safeHref(e.url) ? (
                    <ExternalLink href={e.url}>
                      {e.name} <Icon name="external" size={12} />
                    </ExternalLink>
                  ) : (
                    e.name
                  )}
                </div>
                {stats(e) && <div className="muted small-text">{stats(e)}</div>}
              </td>
              <td>
                {e.method}
                {e.restrictions && <div className="muted small-text">{e.restrictions}</div>}
              </td>
              <td>
                <span className={`tag ${TONE[e.status] ?? ''}`}>{data.statuses[e.status]}</span>
                {(e.last_error || e.detail) && (
                  <div className={`${e.status === 'failing' ? 'fail-text' : 'muted'} small-text`}>{e.last_error ?? e.detail}</div>
                )}
              </td>
              <td className="small-text">{e.cost}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
