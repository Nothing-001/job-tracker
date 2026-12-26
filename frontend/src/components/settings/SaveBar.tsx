import { fades } from '../../motion'

interface Props {
  changed: boolean
  busy: boolean
  error: string | null
  onDiscard: () => void
}

/** At the bottom of a page of settings, once something on it has changed. */
export function SaveBar({ changed, busy, error, onDiscard }: Props) {
  if (!changed) return null
  return (
    <div className="save-bar" ref={fades}>
      {error && <div className="error">{error}</div>}
      <span className="grow">You have changes that aren't saved.</span>
      <button type="button" className="ghost" onClick={onDiscard} disabled={busy}>
        Discard
      </button>
      <button className="primary" disabled={busy}>
        {busy ? 'Saving…' : 'Save'}
      </button>
    </div>
  )
}
