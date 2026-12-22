import { useState } from 'react'
import type { CatalogCompany, SourcesData } from '../../api'
import { ExternalLink } from '../ExternalLink'
import { SourceState } from './SourceState'
import { droppedText } from './types'

/** How each company careers site did on the last check. auto: the ticked companies whose site is read. */
export function CareersSites({ auto, data }: { auto: CatalogCompany[]; data: SourcesData }) {
  const [showAll, setShowAll] = useState(false)
  const failing = auto.filter((c) => c.sources.some((s) => s.ok === false && !s.skipped))
  const unreachable = failing.filter((c) => c.sources.some((s) => s.unreachable || /couldn't connect|timed out/.test(s.error ?? ''))).length
  const rows = showAll ? auto : [...failing, ...auto.filter((c) => !failing.includes(c))].slice(0, 25)
  return (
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
  )
}
