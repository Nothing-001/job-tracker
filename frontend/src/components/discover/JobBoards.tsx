import type { BoardStatus, SourcesData } from '../../api'
import { Row } from '../ui'
import { SourceBadge } from './SourceState'
import { droppedText } from './types'

/** The search APIs and feeds, the ones in use first: how each did, or why a check doesn't read it. */
export function JobBoards({ data }: { data: SourcesData }) {
  const listed = (s: { error: string | null; fetched: number | null; kept: number | null }) =>
    s.error ?? (s.fetched === null ? 'Not checked yet' : `${s.fetched} listed, ${s.kept} new last time`)
  const about = (b: BoardStatus) => {
    if (!b.configured) return b.key_from
    if (!b.enabled) return 'Turned off in Settings.'
    if (!b.in_use) return 'It lists remote jobs, and you leave those out.'
    const dropped = !b.error && droppedText(b.dropped, data.drop_reasons)
    return dropped ? `${listed(b)} (left out: ${dropped})` : listed(b)
  }
  return (
    <>
      {[...data.boards].sort((a, b) => Number(b.in_use) - Number(a.in_use)).map((b) => (
        <Row key={b.id} title={b.name}
          actions={b.in_use ? <SourceBadge ok={b.ok} error={b.error} /> : <span className="tag">{b.configured ? 'Off' : 'Needs a key'}</span>}>
          {about(b)}
        </Row>
      ))}
      {data.feeds.map((f) => (
        <Row key={f.url} title={<span style={{ overflowWrap: 'anywhere' }}>{f.url}</span>} actions={<SourceBadge ok={f.ok} error={f.error} skipped={f.skipped} />}>
          {listed(f)}
        </Row>
      ))}
    </>
  )
}
