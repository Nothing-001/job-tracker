// A job's pay, said two ways. Stated pay looks settled; an estimate is marked ≈ and says whose it is.
import type { Pay } from '../../api'
import { formatPay } from '../../util'

/** Pay in the row's one line: stated pay plainly, estimates with ≈ and whose estimate it is. */
export function PayInline({ pay }: { pay: Pay }) {
  const stated = pay.source === 'posting'
  return (
    <span className={`pay-inline ${stated ? 'pay-stated' : 'pay-estimate'}`} title={pay.note || undefined}>
      {stated ? '' : '≈ '}
      {formatPay(pay)}
      {!stated && <span className="pay-meta"> {pay.source === 'adzuna' ? 'Adzuna' : 'AI'} est.</span>}
    </span>
  )
}

/** The range, then where it came from: stated pay looks settled; estimates say whose, how sure, and on what basis. */
export function PayBadge({ pay }: { pay: Pay }) {
  const stated = pay.source === 'posting'
  const basis = pay.source === 'ai' ? pay.note.replace(/^AI estimate:\s*/, '') : ''
  return (
    <>
      <span className={`pay ${stated ? 'pay-stated' : 'pay-estimate'}`} title={pay.note || undefined}>
        <b>
          {stated ? '' : '≈ '}
          {formatPay(pay)}
        </b>
        <span className="pay-meta">
          {stated ? 'from the posting' : `${pay.source === 'adzuna' ? 'Adzuna' : 'AI'} estimate · ${pay.confidence} confidence`}
        </span>
      </span>
      {basis && (
        <span className="muted small-text pay-basis" title={basis}>
          {basis}
        </span>
      )}
    </>
  )
}
