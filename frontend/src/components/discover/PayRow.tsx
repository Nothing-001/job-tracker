import { useState } from 'react'
import { api } from '../../api'
import type { Posting } from '../../api'
import { useAction } from '../../hooks'
import Icon from '../Icon'
import { Spinner } from '../ui'
import { payBasis } from './PayLabels'

interface Props {
  p: Posting
  aiReady: boolean
  /** The job with its new pay. */
  onChanged: (updated: Posting) => void
}

/** What a job's pay rests on when its posting doesn't state any, and what you can do about it: have it estimated, or say what you know. */
export function PayRow({ p, aiReady, onChanged }: Props) {
  const { run, submit, busy, error } = useAction('inline')
  const [typed, setTyped] = useState<string | null>(null) // null: the box is closed
  const enter = async (text: string) => {
    onChanged(await api.enterPay(p.id, text))
    setTyped(null)
  }
  if (p.pay?.source === 'posting') return null
  if (typed !== null) {
    return (
      <form className="pay-row" onSubmit={submit(() => enter(typed))}>
        <input autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="What this job pays"
          placeholder="18-22 LPA, or 40,000 a month" />
        <button className="small primary" disabled={busy || !typed.trim()}>
          {busy && <Spinner />} Save
        </button>
        <button type="button" className="small ghost" onClick={() => setTyped(null)}>
          Cancel
        </button>
        {error && <span className="small-text fail-text">{error}</span>}
      </form>
    )
  }
  const yours = p.pay?.source === 'you'
  return (
    <div className="pay-row small-text">
      <span className="muted">
        {yours ? `You entered this pay. ${p.company || 'The company'}'s other jobs are estimated from it.` : p.pay ? payBasis(p.pay) : 'Pay not stated.'}
      </span>
      {!p.pay && aiReady && p.status !== 'expired' && (
        <button className="link small-text" onClick={() => run(async () => onChanged(await api.estimatePay(p.id)))} disabled={busy}>
          {busy ? <Spinner /> : <Icon name="sparkle" size={13} />} Estimate pay
        </button>
      )}
      {yours ? (
        <button className="link small-text" onClick={() => run(() => enter(''))} disabled={busy}>
          Remove it
        </button>
      ) : (
        <button className="link small-text" onClick={() => setTyped('')}
          title="From campus placements, a recruiter or a friend. The company's other jobs are then estimated from it.">
          <Icon name="edit" size={13} /> I know the pay
        </button>
      )}
      {error && <span className="fail-text">{error}</span>}
    </div>
  )
}
