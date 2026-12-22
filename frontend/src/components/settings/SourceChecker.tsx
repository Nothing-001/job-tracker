import { useState } from 'react'
import { api } from '../../api'
import type { SourceCheck } from '../../api'
import { useAction } from '../../hooks'
import Icon from '../Icon'
import { Spinner } from '../ui'

/** Try a careers link or a company name before adding it: which platform it's on, and what it lists today. */
export function SourceChecker({ onAdd }: { onAdd: (line: string) => void }) {
  const [value, setValue] = useState('')
  const [result, setResult] = useState<SourceCheck | null>(null)
  const { run, busy, error } = useAction('inline')
  const check = () => {
    if (!value.trim()) return
    setResult(null)
    run(async () => setResult(await api.checkSource(value.trim())))
  }
  return (
    <div className="checker">
      <div className="row">
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              check()
            }
          }}
          placeholder="Try a link or company name before adding it"
        />
        <button type="button" onClick={check} disabled={busy || !value.trim()}>
          {busy ? <Spinner /> : <Icon name="search" size={14} />} Check
        </button>
      </div>
      {error && <div className="error" style={{ marginTop: 8 }}>{error}</div>}
      {result && (
        <div className="info-box" style={{ marginTop: 8 }}>
          <b>{result.company ?? 'This board'}</b> on {result.platform}: {result.fetched} openings listed, {result.in_india} in India.
          {result.sample.length > 0 && (
            <ul className="plain" style={{ margin: '6px 0' }}>
              {result.sample.map((s, i) => (
                <li key={i}>
                  {s.title}
                  {s.location ? ` · ${s.location}` : ''}
                </li>
              ))}
            </ul>
          )}
          <button
            type="button"
            className="small primary"
            onClick={() => {
              onAdd(result.resolved ?? result.token)
              setResult(null)
              setValue('')
            }}
          >
            <Icon name="plus" size={14} /> Add to my list
          </button>
        </div>
      )}
    </div>
  )
}
