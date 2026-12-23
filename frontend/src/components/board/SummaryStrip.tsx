import { api, label } from '../../api'
import type { Application } from '../../api'
import { useLoad } from '../../hooks'
import { fmtDateTime, plural, utcTime } from '../../util'
import { Figure } from '../ui'

const TRACKING = ['application_received', 'oa_invite', 'interview_invite', 'offer', 'rejection']

/** The strip above the board: what's in progress, new matches, recent inbox updates, and the next scheduled round. */
export function SummaryStrip({ apps }: { apps: Application[] }) {
  const { data: jobs } = useLoad(api.jobCount, 'quiet')
  const { data: updates } = useLoad(recentUpdates, 'quiet')
  const { data: next } = useLoad(nextRound, 'quiet')
  const having = (...statuses: string[]) => apps.filter((a) => statuses.includes(a.status)).length
  const offers = having('offer')
  return (
    <div className="summary">
      <Figure name="In progress" value={having('applied', 'oa', 'interviewing')}
        note={offers ? `${plural(offers, 'offer')} received` : `${having('wishlist')} on the wishlist`} />
      <Figure name="New matches" value={jobs?.strong ?? '—'} note="in Discover" to="/discover" />
      <Figure name="Inbox updates" value={updates ?? '—'} note="in the last 7 days" to="/inbox" />
      <Figure name="Next up" words={next ? `${next.title || label(next.round_type)} · ${next.company}` : 'Nothing scheduled'}
        note={next ? fmtDateTime(next.scheduled_at) : 'Rounds with a date show here'} to={next ? `/applications/${next.application_id}` : '/upcoming'} />
    </div>
  )
}

const recentUpdates = async () => {
  const weekAgo = Date.now() - 7 * 86400_000
  return (await api.emails()).filter((m) => TRACKING.includes(m.category) && utcTime(m.received_at) > weekAgo).length
}

const nextRound = async () => {
  const at = (r: { scheduled_at: string | null }) => (r.scheduled_at ? new Date(r.scheduled_at).getTime() : 0)
  const ahead = (await api.listRounds()).filter((r) => r.outcome === 'pending' && at(r) > Date.now() - 3600_000)
  return ahead.sort((a, b) => at(a) - at(b))[0]
}
