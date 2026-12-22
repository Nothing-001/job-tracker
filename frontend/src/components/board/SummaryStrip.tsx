import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, label } from '../../api'
import type { Application } from '../../api'
import { fmtDateTime, utcTime } from '../../util'
import Icon from '../Icon'

const TRACKING = new Set(['application_received', 'oa_invite', 'interview_invite', 'offer', 'rejection'])

interface Summary {
  matches: number | null
  updates: number | null
  next: { text: string; to: string; when: string } | null
}

/** The strip above the board: what's in progress, new matches, recent inbox updates, and the next scheduled round. */
export function SummaryStrip({ apps }: { apps: Application[] }) {
  const [summary, setSummary] = useState<Summary>({ matches: null, updates: null, next: null })
  useEffect(() => {
    Promise.allSettled([api.jobCount(), api.emails({}), api.listRounds()]).then(([jobs, mails, rounds]) => {
      const weekAgo = Date.now() - 7 * 86400_000
      const now = Date.now()
      const next =
        rounds.status === 'fulfilled'
          ? rounds.value
              .filter((r) => r.scheduled_at && r.outcome === 'pending' && new Date(r.scheduled_at).getTime() > now - 3600_000)
              .sort((a, b) => (a.scheduled_at ?? '').localeCompare(b.scheduled_at ?? ''))[0]
          : undefined
      setSummary({
        matches: jobs.status === 'fulfilled' ? jobs.value.strong : null,
        updates:
          mails.status === 'fulfilled'
            ? mails.value.filter((m) => TRACKING.has(m.category) && utcTime(m.received_at) > weekAgo).length
            : null,
        next: next
          ? { text: `${next.title || label(next.round_type)} · ${next.company}`, to: `/applications/${next.application_id}`, when: fmtDateTime(next.scheduled_at) }
          : null,
      })
    })
  }, [])
  const active = apps.filter((a) => ['applied', 'oa', 'interviewing'].includes(a.status)).length
  const offers = apps.filter((a) => a.status === 'offer').length

  return (
    <div className="summary">
      <div className="card">
        <span className="label">
          <Icon name="board" size={14} /> In progress
        </span>
        <span className="summary-v">{active}</span>
        <span className="muted small-text">{offers ? `${offers} offer${offers > 1 ? 's' : ''} received` : `${apps.filter((a) => a.status === 'wishlist').length} on the wishlist`}</span>
      </div>
      <Link className="card" to="/discover">
        <span className="label">
          <Icon name="compass" size={14} /> New matches
        </span>
        <span className="summary-v">{summary.matches ?? '—'}</span>
        <span className="muted small-text">in Discover</span>
      </Link>
      <Link className="card" to="/inbox">
        <span className="label">
          <Icon name="inbox" size={14} /> Inbox updates
        </span>
        <span className="summary-v">{summary.updates ?? '—'}</span>
        <span className="muted small-text">in the last 7 days</span>
      </Link>
      <Link className="card" to={summary.next?.to ?? '/upcoming'}>
        <span className="label">
          <Icon name="calendar" size={14} /> Next up
        </span>
        <span className="next-up">{summary.next?.text ?? 'Nothing scheduled'}</span>
        <span className="muted small-text">{summary.next?.when ?? 'Rounds with a date show here'}</span>
      </Link>
    </div>
  )
}
