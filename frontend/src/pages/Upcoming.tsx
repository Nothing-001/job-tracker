import { Link, useNavigate } from 'react-router-dom'
import { api, label } from '../api'
import Icon from '../components/Icon'
import { EmptyState, PageHeader, Skeleton } from '../components/ui'
import { useLoad } from '../hooks'
import { dayOf, daysUntil, fmtDate, fmtDateTime, localIso, onLaptop, openExternal, relDays, timeZone } from '../util'

const KINDS = { round: 'Round', deadline: 'Deadline', follow_up: 'Follow up' }

interface Item {
  kind: keyof typeof KINDS
  id: number // the round's, or the application's
  appId: number
  title: string
  start: string // a round's local date and time, or a date
}

const CLOSED = ['rejected', 'withdrawn', 'ghosted', 'offer']

/** What's on the calendar: rounds to come, and the dates of the applications still going. */
const ahead = async (): Promise<Item[]> => {
  const [rounds, apps] = await Promise.all([api.listRounds(), api.listApplications()])
  const items = [
    ...rounds
      .filter((r) => r.outcome === 'pending')
      .map((r) => ({ kind: 'round' as const, id: r.id, appId: r.application_id, title: `${r.company} — ${r.title || label(r.round_type)}`, start: r.scheduled_at })),
    ...apps
      .filter((a) => !CLOSED.includes(a.status))
      .flatMap((a) => {
        const one = { id: a.id, appId: a.id, title: `${a.company} — ${a.role}` }
        return [{ ...one, kind: 'deadline' as const, start: a.deadline }, { ...one, kind: 'follow_up' as const, start: a.follow_up_on }]
      }),
  ]
  return items.filter((i): i is Item => !!i.start).sort((x, y) => x.start.localeCompare(y.start))
}

export default function Upcoming() {
  const navigate = useNavigate()
  const { data: items, error } = useLoad(ahead, 'inline')

  if (error) return <div className="error">{error}</div>
  if (!items) return <Skeleton rows={3} />

  const between = (from: number, to: number) => items.filter((i) => daysUntil(i.start) >= from && daysUntil(i.start) <= to)
  return (
    <div className="narrow">
      <PageHeader
        title="Upcoming"
        subtitle="Interview rounds, assessment deadlines and follow-ups across all your applications."
        actions={
          <button className="ghost small" onClick={() => navigate('/settings?tab=connections')} title="Keep these in Google Calendar or your phone's calendar">
            <Icon name="calendar" size={14} /> Calendar sync
          </button>
        }
      />
      {items.length === 0 && (
        <EmptyState icon="calendar" title="Nothing scheduled">
          Rounds with a date, deadlines and follow-up dates show up here. Interview invites in your inbox add them automatically.
        </EmptyState>
      )}
      <Group title="Overdue" items={between(-Infinity, -1)} late />
      <Group title="Next 14 days" items={between(0, 14)} />
      <Group title="Later" items={between(15, Infinity)} />
    </div>
  )
}

function Group({ title, items, late }: { title: string; items: Item[]; late?: boolean }) {
  if (items.length === 0) return null
  return (
    <section className="card upcoming">
      <h2>{title}</h2>
      <ul>
        {items.map((i) => (
          <li key={i.kind + i.id}>
            <span className={`when ${late ? 'late' : ''}`}>{relDays(daysUntil(i.start))}</span>
            <span className={`tag k-${i.kind}`}>{KINDS[i.kind]}</span>
            <Link to={`/applications/${i.appId}`}>{i.title}</Link>
            <span className="muted right">{i.kind === 'round' ? fmtDateTime(i.start) : fmtDate(i.start)}</span>
            <button
              className="ghost small cal-add"
              title="Add to Google Calendar"
              aria-label={`Add ${i.title} to Google Calendar`}
              onClick={() => openExternal(googleCalendarLink(i))}
            >
              <Icon name="calendar" size={14} />
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}

// Google Calendar's "new event" page, filled in: one tap to save it, at once (a subscribed calendar can lag hours).
function googleCalendarLink(i: Item): string {
  const round = i.kind === 'round'
  const start = new Date(i.start) // a round's time was entered on this computer's clock; the other dates take the whole day
  const span = round ? [start, new Date(start.getTime() + 3600_000)] : [dayOf(i.start), dayOf(i.start, 1)]
  const dates = span.map((d) => localIso(d).slice(0, round ? 19 : 10).replace(/[-:]/g, '')).join('/')
  const params = new URLSearchParams({ action: 'TEMPLATE', text: `${round ? '' : `${KINDS[i.kind]}: `}${i.title}`, dates })
  if (timeZone()) params.set('ctz', timeZone())
  if (!onLaptop()) params.set('details', `Open in Job Tracker: ${window.location.origin}/applications/${i.appId}`)
  return `https://calendar.google.com/calendar/render?${params}`
}
