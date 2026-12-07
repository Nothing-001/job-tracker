import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, label } from '../api'
import type { Application, RoundWithApp } from '../api'
import { EmptyState, PageHeader, Skeleton } from '../components/ui'
import { daysUntil, fmtDate, fmtDateTime, relDays } from '../util'

interface Item {
  key: string
  when: number // days from today
  sortKey: string
  appId: number
  title: string
  sub: string
  kind: 'round' | 'deadline' | 'follow_up'
}

const CLOSED = new Set(['rejected', 'withdrawn', 'ghosted', 'offer'])

export default function Upcoming() {
  const [items, setItems] = useState<Item[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([api.listRounds(), api.listApplications()])
      .then(([rounds, apps]) => setItems(build(rounds, apps)))
      .catch((e) => setError(e.message))
  }, [])

  if (error) return <div className="error">{error}</div>
  if (!items) return <Skeleton rows={3} />

  const overdue = items.filter((i) => i.when < 0)
  const soon = items.filter((i) => i.when >= 0 && i.when <= 14)
  const later = items.filter((i) => i.when > 14)

  return (
    <div className="narrow">
      <PageHeader title="Upcoming" subtitle="Interview rounds, assessment deadlines and follow-ups across all your applications." />
      {items.length === 0 && (
        <EmptyState icon="calendar" title="Nothing scheduled">
          Rounds with a date, deadlines and follow-up dates show up here. Interview invites in your inbox add them automatically.
        </EmptyState>
      )}
      <Group title="Overdue" items={overdue} late />
      <Group title="Next 14 days" items={soon} />
      <Group title="Later" items={later} />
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
          <li key={i.key}>
            <span className={`when ${late ? 'late' : ''}`}>{relDays(i.when)}</span>
            <span className={`tag k-${i.kind}`}>{i.kind === 'round' ? 'Round' : i.kind === 'deadline' ? 'Deadline' : 'Follow up'}</span>
            <Link to={`/applications/${i.appId}`}>{i.title}</Link>
            <span className="muted right">{i.sub}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function build(rounds: RoundWithApp[], apps: Application[]): Item[] {
  const out: Item[] = []
  for (const r of rounds) {
    if (!r.scheduled_at || r.outcome !== 'pending') continue
    out.push({
      key: `r${r.id}`,
      when: daysUntil(r.scheduled_at),
      sortKey: r.scheduled_at,
      appId: r.application_id,
      title: `${r.company} — ${r.title || label(r.round_type)}`,
      sub: fmtDateTime(r.scheduled_at),
      kind: 'round',
    })
  }
  for (const a of apps) {
    if (CLOSED.has(a.status)) continue
    if (a.deadline)
      out.push({
        key: `d${a.id}`,
        when: daysUntil(a.deadline),
        sortKey: a.deadline,
        appId: a.id,
        title: `${a.company} — ${a.role}`,
        sub: fmtDate(a.deadline),
        kind: 'deadline',
      })
    if (a.follow_up_on)
      out.push({
        key: `f${a.id}`,
        when: daysUntil(a.follow_up_on),
        sortKey: a.follow_up_on,
        appId: a.id,
        title: `${a.company} — ${a.role}`,
        sub: fmtDate(a.follow_up_on),
        kind: 'follow_up',
      })
  }
  return out.sort((x, y) => x.sortKey.localeCompare(y.sortKey))
}
