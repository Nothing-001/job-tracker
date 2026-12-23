import { Link } from 'react-router-dom'
import { label } from '../../api'
import type { Application } from '../../api'
import { daysUntil, plural, relDays } from '../../util'

/** One application on the board: drag it to another column, or open it. */
export function AppCard({ app }: { app: Application }) {
  const dates = [['Deadline', app.deadline], ['Follow up', app.follow_up_on]] as const
  const urgent = dates.flatMap(([what, day]) => (day ? [{ what, n: daysUntil(day) }] : [])).filter((d) => d.n <= 3 && d.n >= -7)

  return (
    <Link
      to={`/applications/${app.id}`}
      className="app-card"
      draggable
      onDragStart={(e) => e.dataTransfer.setData('text/plain', String(app.id))}
    >
      <div className="company">{app.company}</div>
      <div className="role">{app.role}</div>
      <div className="meta">
        <span className={`tag rt-${app.role_type}`}>{label(app.role_type)}</span>
        {app.location && <span className="muted">{app.location}</span>}
        {app.round_count > 0 && <span className="muted">{plural(app.round_count, 'round')}</span>}
        {['rejected', 'withdrawn', 'ghosted'].includes(app.status) && <span className="tag">{label(app.status)}</span>}
      </div>
      {urgent.map((d) => (
        <div key={d.what} className={`due ${d.n < 0 ? 'late' : ''}`}>
          {d.what} {relDays(d.n)}
        </div>
      ))}
    </Link>
  )
}
