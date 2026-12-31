// A job's pay in its row's one line: plainly when it's stated, with ≈ and whose estimate it is when it isn't.
import type { Pay } from '../../api'

export function PayInline({ pay }: { pay: Pay }) {
  return (
    <span className={`pay-inline ${pay.estimate ? 'pay-estimate' : 'pay-stated'}`} title={pay.note || undefined}>
      {pay.estimate && '≈ '}
      {pay.words}
      {pay.estimate && <span className="pay-meta"> {pay.estimate}</span>}
    </span>
  )
}
