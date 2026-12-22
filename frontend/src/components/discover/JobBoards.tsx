import type { SourcesData } from '../../api'
import { SourceBadge } from './SourceState'
import { droppedText } from './types'

/** The search APIs and feeds: on or off, whether one needs a key, and how each did. */
export function JobBoards({ data }: { data: SourcesData }) {
  return (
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
  )
}
