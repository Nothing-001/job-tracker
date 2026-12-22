import type { SkipReason } from '../../api'

export function SourceBadge({ ok, error, skipped }: { ok: boolean | null; error?: string | null; skipped?: SkipReason | null }) {
  if (skipped === 'robots') return <span className="tag" title={error ?? ''}>Opted out</span>
  if (skipped === 'no_feed') return <span className="tag" title={error ?? ''}>No public feed</span>
  if (ok === null || ok === undefined) return <span className="tag">Not checked yet</span>
  return ok ? <span className="tag st-ok">Working</span> : <span className="tag st-error" title={error ?? ''}>Failed</span>
}

/** The status cell: badge plus the reason, muted when the source was left out on purpose or read in part. */
export function SourceState({ ok, error, skipped, note }: { ok: boolean | null; error: string | null; skipped: SkipReason | null; note?: string | null }) {
  return (
    <>
      <SourceBadge ok={ok} error={error} skipped={skipped} />
      {error && <div className={`${skipped ? 'muted' : 'fail-text'} small-text`}>{error}</div>}
      {note && <div className="muted small-text">{note}</div>}
    </>
  )
}
