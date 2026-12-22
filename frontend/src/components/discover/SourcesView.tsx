import { useState } from 'react'
import type { CatalogCompany, SkipReason, SourcesData } from '../../api'
import Icon from '../Icon'
import { Skeleton } from '../ui'
import { SourceRegistry } from './SourceRegistry'
import { ExternalLink } from '../ExternalLink'
import { ago } from '../../util'

function SourceBadge({ ok, error, skipped }: { ok: boolean | null; error?: string | null; skipped?: SkipReason | null }) {
  if (skipped === 'robots') return <span className="tag" title={error ?? ''}>Opted out</span>
  if (skipped === 'no_feed') return <span className="tag" title={error ?? ''}>No public feed</span>
  if (ok === null || ok === undefined) return <span className="tag">Not checked yet</span>
  return ok ? <span className="tag st-ok">Working</span> : <span className="tag st-error" title={error ?? ''}>Failed</span>
}

/** The status cell: badge plus the reason, muted when the source was left out on purpose or read in part. */
function SourceState({ ok, error, skipped, note }: { ok: boolean | null; error: string | null; skipped: SkipReason | null; note?: string | null }) {
  return (
    <>
      <SourceBadge ok={ok} error={error} skipped={skipped} />
      {error && <div className={`${skipped ? 'muted' : 'fail-text'} small-text`}>{error}</div>}
      {note && <div className="muted small-text">{note}</div>}
    </>
  )
}

/** "22 somewhere else · 5 above your level": why openings a source listed weren't added. */
function droppedText(dropped: Record<string, number> | undefined, reasons: Record<string, string>): string {
  return Object.entries(dropped ?? {})
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([k, n]) => `${n} ${reasons[k] ?? k}`)
    .join(' · ')
}

const noFeed = (c: CatalogCompany) => c.sources.length > 0 && c.sources.every((s) => s.skipped === 'no_feed')

export function SourcesView({ data, onManage }: { data: SourcesData | null; onManage: () => void }) {
  const [showAll, setShowAll] = useState(false)
  if (!data) return <Skeleton rows={4} />
  const chosen = data.companies.filter((c) => c.selected)
  const auto = chosen.filter((c) => c.automatic && !noFeed(c))
  // Companies to check yourself: their own portals, plus ones whose platform turned out to have no public feed.
  const portals = chosen.filter((c) => !c.automatic || noFeed(c))
  const failing = auto.filter((c) => c.sources.some((s) => s.ok === false && !s.skipped))
  const unreachable = failing.filter((c) => c.sources.some((s) => s.unreachable || /couldn't connect|timed out/.test(s.error ?? ''))).length
  const rows = showAll ? auto : [...failing, ...auto.filter((c) => !failing.includes(c))].slice(0, 25)
  const last = data.last_run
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
    <div className="settings-grid">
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
              <span className="summary-v">{last.read ?? data.planned}</span>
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

      <div className="card">
        <div className="section-head">
          <h2>Company careers sites ({auto.length})</h2>
          {auto.length > 25 && (
            <button className="link small-text" onClick={() => setShowAll(!showAll)}>
              {showAll ? 'Show fewer' : `Show all ${auto.length}`}
            </button>
          )}
        </div>
        {failing.length > 0 &&
          (unreachable >= failing.length / 2 ? (
            <div className="warn-box">
              {failing.length} couldn't be reached last time, which usually means the internet connection dropped or a firewall/VPN
              blocked them. They're retried on every check.
            </div>
          ) : (
            <div className="warn-box">
              {failing.length} couldn't be read last time. Companies sometimes move to a new careers site: open it, copy a job link, and
              add it under Settings → Job search → Other careers sites.
            </div>
          ))}
        <table className="table">
          <thead>
            <tr>
              <th>Company</th>
              <th>Platform</th>
              <th>Status</th>
              <th style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>Listed / new</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) =>
              c.sources.map((s, i) => (
                <tr key={s.token}>
                  <td>
                    {i === 0 && c.sources.length === 1 ? (
                      <b>{c.name}</b>
                    ) : (
                      <>
                        {i === 0 && <b>{c.name}</b>}
                        <div className="muted small-text">{s.board}</div>
                      </>
                    )}
                  </td>
                  <td>
                    {s.careers_url ? (
                      <ExternalLink href={s.careers_url}>
                        {s.platform}
                      </ExternalLink>
                    ) : (
                      s.platform
                    )}
                  </td>
                  <td>
                    <SourceState ok={s.ok} error={s.error} skipped={s.skipped} note={s.note} />
                  </td>
                  <td style={{ textAlign: 'right' }} className="muted">
                    {s.fetched ?? '—'} / {s.kept ?? '—'}
                    {droppedText(s.dropped, data.drop_reasons) && (
                      <div className="small-text dropped" title="Openings listed but not added, and why">
                        left out: {droppedText(s.dropped, data.drop_reasons)}
                      </div>
                    )}
                  </td>
                </tr>
              )),
            )}
            {data.custom.map((s) => (
              <tr key={s.token}>
                <td>
                  <b>{s.label}</b> <span className="tag">yours</span>
                </td>
                <td>{s.careers_url ? <ExternalLink href={s.careers_url}>{s.platform}</ExternalLink> : s.platform}</td>
                <td>
                  <SourceState ok={s.ok} error={s.error} skipped={s.skipped} note={s.note} />
                </td>
                <td style={{ textAlign: 'right' }} className="muted">
                  {s.fetched ?? '—'} / {s.kept ?? '—'}
                  {droppedText(s.dropped, data.drop_reasons) && (
                    <div className="small-text dropped">left out: {droppedText(s.dropped, data.drop_reasons)}</div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h2>Job boards &amp; feeds</h2>
        {data.boards.map((b) => (
          <div className="setting-row" key={b.id}>
            <div>
              <div style={{ fontWeight: 600 }}>{b.name}</div>
              <div className="muted small-text">
                {!b.configured
                  ? b.key_from
                  : !b.enabled
                    ? 'Turned off in Settings.'
                    : b.error ??
                      (b.fetched !== null
                        ? `${b.fetched} listed, ${b.kept} new last time${droppedText(b.dropped, data.drop_reasons) ? ` (left out: ${droppedText(b.dropped, data.drop_reasons)})` : ''}`
                        : 'Not checked yet')}
              </div>
            </div>
            {b.configured && b.enabled ? <SourceBadge ok={b.ok} error={b.error} /> : <span className="tag">{b.configured ? 'Off' : 'Needs a key'}</span>}
          </div>
        ))}
        {data.feeds.map((f) => (
          <div className="setting-row" key={f.url}>
            <div className="grow" style={{ overflowWrap: 'anywhere' }}>
              <div style={{ fontWeight: 600 }}>{f.url}</div>
              <div className="muted small-text">{f.error ?? (f.fetched !== null ? `${f.fetched} listed, ${f.kept} new last time` : 'Not checked yet')}</div>
            </div>
            <SourceBadge ok={f.ok} error={f.error} skipped={f.skipped} />
          </div>
        ))}
      </div>

      {portals.length > 0 && (
        <div className="card">
          <h2>Check these yourself ({portals.length})</h2>
          <p className="muted" style={{ marginTop: 0 }}>
            These companies' careers sites can't be read automatically: they run their own portals, or have no public job feed.
            Create a job alert on each: once Gmail is connected, the alert emails add their openings here.
          </p>
          <div className="portal-grid">
            {portals.map((c) => (
              <ExternalLink key={c.id} className="portal" href={c.portal}>
                <b>{c.name}</b>
                <span className="muted small-text">{c.hubs.join(', ')}</span>
                {c.note && <span className="small-text">{c.note}</span>}
              </ExternalLink>
            ))}
          </div>
        </div>
      )}

      <SourceRegistry />

      <div className="card">
        <h2>Job-alert emails</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Sites like LinkedIn and Naukri don't allow automated reading, but their alert emails do the same job. Turn alerts on for
          the roles and cities you want, and Gmail sync adds every job in them here.
        </p>
        <div className="chips">
          {data.alerts
            .filter((a) => a.setup_url)
            .map((a) => (
              <ExternalLink key={a.id} className="filter" href={a.setup_url}>
                {a.name} <Icon name="external" size={12} />
              </ExternalLink>
            ))}
        </div>
        <ul className="alert-status">
          {data.alerts
            .filter((a) => a.setup_url)
            .map((a) => (
              <li key={a.id}>
                <b>{a.name}</b>
                {a.emails > 0 ? (
                  <span className="chip">
                    {a.jobs} {a.jobs === 1 ? 'job' : 'jobs'} from {a.emails} {a.emails === 1 ? 'email' : 'emails'}
                    {a.last_email ? `, last email ${ago(a.last_email)}` : ''}
                  </span>
                ) : (
                  <span className="chip gap">No alert email yet: switch an alert on</span>
                )}
              </li>
            ))}
        </ul>
      </div>
    </div>
  )
}
