// A job's pay. What the posting states, or you do, looks settled; an estimate is marked ≈ and says whose it is.
import type { Pay } from '../../api'
import { formatPay } from '../../util'

const settled = (pay: Pay) => pay.source === 'posting' || pay.source === 'you'

/** Pay in the row's one line: settled pay plainly, estimates with ≈ and whose estimate it is. */
export function PayInline({ pay }: { pay: Pay }) {
  const stated = settled(pay)
  return (
    <span className={`pay-inline ${stated ? 'pay-stated' : 'pay-estimate'}`} title={pay.note || undefined}>
      {stated ? '' : '≈ '}
      {formatPay(pay)}
      {!stated && <span className="pay-meta"> {pay.source === 'adzuna' ? 'Adzuna' : 'AI'} est.</span>}
    </span>
  )
}

/** What an estimate rests on, and how sure it is. Nothing for pay that's settled. */
// eslint-disable-next-line react-refresh/only-export-components
export function payBasis(pay: Pay): string {
  if (settled(pay)) return ''
  const basis = pay.source === 'ai' ? pay.note.replace(/^AI estimate:\s*/, '') : ''
  return `Pay is ${pay.source === 'adzuna' ? "Adzuna's" : "the AI's"} estimate, ${pay.confidence} confidence${basis && `: ${basis}`}`
}
