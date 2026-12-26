import { api, label } from '../../api'
import type { Application } from '../../api'
import { useLoad } from '../../hooks'
import { kept } from '../../kept'
import { fmtDateTime, plural } from '../../util'
import { Figure } from '../ui'

const numbers = kept('board numbers', api.boardNumbers)

/** The strip above the board: what's in progress, new matches, recent inbox updates, and the next scheduled round. `apps` is null while they load. */
export function SummaryStrip({ apps }: { apps: Application[] | null }) {
  const { data: now } = useLoad(numbers(), 'quiet')
  const next = now?.next
  const having = (...statuses: string[]) => apps?.filter((a) => statuses.includes(a.status)).length
  const offers = having('offer')
  return (
    <div className="summary">
      <Figure name="In progress" value={having('applied', 'oa', 'interviewing')}
        note={offers ? `${plural(offers, 'offer')} received` : `${having('wishlist') ?? '—'} on the wishlist`} />
      <Figure name="New matches" value={now?.matches} note="in Discover" to="/discover" />
      <Figure name="Inbox updates" value={now?.updates} note="in the last 7 days" to="/inbox" />
      <Figure name="Next up" words={now && (next ? `${next.title || label(next.round_type)} · ${next.company}` : 'Nothing scheduled')}
        note={next ? fmtDateTime(next.scheduled_at) : 'Rounds with a date show here'} to={next ? `/applications/${next.application_id}` : '/upcoming'} />
    </div>
  )
}
