import { useCallback, useEffect, useMemo, useState } from 'react'
import type { DragEvent } from 'react'
import { Link } from 'react-router-dom'
import { ROLE_TYPES, api, label } from '../api'
import type { Application, ApplicationFields, QuietApplication, Resume, Status } from '../api'
import ApplicationForm from '../components/ApplicationForm'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { PageHeader } from '../components/ui'
import { daysUntil, fmtDateTime, relDays } from '../util'

const TRACKING = new Set(['application_received', 'oa_invite', 'interview_invite', 'offer', 'rejection'])

interface Summary {
  matches: number | null
  updates: number | null
  next: { text: string; to: string; when: string } | null
}

const ACTIVE: Status[] = ['wishlist', 'applied', 'oa', 'interviewing', 'offer']
const CLOSED: Status[] = ['rejected', 'withdrawn', 'ghosted']

export default function Board() {
  const toast = useToast()
  const [apps, setApps] = useState<Application[]>([])
  const [summary, setSummary] = useState<Summary>({ matches: null, updates: null, next: null })
  const [resumes, setResumes] = useState<Resume[]>([])
  const [q, setQ] = useState('')
  const [roleType, setRoleType] = useState('')
  const [showClosed, setShowClosed] = useState(false)
  const [adding, setAdding] = useState(false)
  const [dragOver, setDragOver] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [quiet, setQuiet] = useState<QuietApplication[]>([])
  const [reviewing, setReviewing] = useState(false)

  const load = useCallback(() => {
    api
      .listApplications({ q, role_type: roleType })
      .then(setApps)
      .catch((e) => setError(e.message))
  }, [q, roleType])

  useEffect(() => {
    const t = setTimeout(load, 200)
    return () => clearTimeout(t)
  }, [load])

  useEffect(() => {
    api.quietApplications().then(setQuiet).catch(() => {})
  }, [apps])

  // "Looks ghosted?": mark it, or "Not yet" (asked again in two weeks).
  const settleQuiet = async (id: number, ghosted: boolean) => {
    try {
      if (ghosted) await api.markGhosted(id)
      else await api.snoozeQuiet(id)
      const left = quiet.filter((q) => q.id !== id)
      setQuiet(left)
      if (left.length === 0) setReviewing(false)
      if (ghosted) load()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  useEffect(() => {
    api.listResumes().then(setResumes).catch(() => {})
    // The strip above the board: new matches, recent inbox updates, and the next scheduled round.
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
            ? mails.value.filter((m) => TRACKING.has(m.category) && new Date(m.received_at + 'Z').getTime() > weekAgo).length
            : null,
        next: next
          ? { text: `${next.title || label(next.round_type)} · ${next.company}`, to: `/applications/${next.application_id}`, when: fmtDateTime(next.scheduled_at) }
          : null,
      })
    })
  }, [])

  const byStatus = useMemo(() => {
    const m: Record<string, Application[]> = {}
    for (const a of apps) (m[a.status] ??= []).push(a)
    return m
  }, [apps])
  const closed = CLOSED.flatMap((s) => byStatus[s] ?? [])

  const move = async (id: number, status: Status) => {
    const prev = apps
    setApps((xs) => xs.map((a) => (a.id === id ? { ...a, status } : a)))
    try {
      await api.updateApplication(id, { status })
      load()
    } catch (e) {
      setApps(prev)
      toast.error((e as Error).message)
    }
  }

  const onDrop = (status: Status) => (e: DragEvent) => {
    e.preventDefault()
    setDragOver(null)
    const id = Number(e.dataTransfer.getData('text/plain'))
    const app = apps.find((a) => a.id === id)
    if (app && app.status !== status) move(id, status)
  }

  const column = (key: string, title: string, items: Application[], dropStatus: Status) => (
    <section
      key={key}
      className={`column ${dragOver === key ? 'drop' : ''}`}
      onDragOver={(e) => {
        e.preventDefault()
        setDragOver(key)
      }}
      onDragLeave={() => setDragOver((d) => (d === key ? null : d))}
      onDrop={onDrop(dropStatus)}
    >
      <header>
        <span className={`dot s-${key}`} />
        {title}
        <span className="count">{items.length}</span>
      </header>
      <div className="cards">
        {items.map((a) => (
          <AppCard key={a.id} app={a} />
        ))}
        {items.length === 0 && <div className="empty">Drop here</div>}
      </div>
    </section>
  )

  const create = async (v: ApplicationFields) => {
    await api.createApplication(v)
    setAdding(false)
    toast.success(`Added ${v.company}`)
    load()
  }
  const active = apps.filter((a) => ['applied', 'oa', 'interviewing'].includes(a.status)).length
  const offers = apps.filter((a) => a.status === 'offer').length

  return (
    <div>
      <PageHeader
        title="Pipeline"
        actions={
          <button className="primary" onClick={() => setAdding(true)}>
            <Icon name="plus" /> Add application
          </button>
        }
      />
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
      {quiet.length > 0 && (
        <div className="quiet-strip">
          <span>
            {quiet.length === 1 ? '1 application has' : `${quiet.length} applications have`} had no reply for{' '}
            {Math.min(...quiet.map((q) => q.days))}+ days.
          </span>
          <button className="small" onClick={() => setReviewing(true)}>
            Review
          </button>
        </div>
      )}
      {reviewing && (
        <Modal title="No reply for a while" onClose={() => setReviewing(false)}>
          <p className="muted small-text" style={{ marginTop: 0 }}>
            Still waiting on these. Mark one ghosted to move it to Closed, or press Not yet to be asked again in two weeks.
          </p>
          {quiet.map((q) => (
            <div className="setting-row" key={q.id}>
              <div className="grow">
                <div className="row-title">
                  <Link to={`/applications/${q.id}`}>{q.company}</Link> · {q.role}
                </div>
                <div className="muted small-text">
                  {label(q.status)} · last news {q.days} days ago
                </div>
              </div>
              <div className="head-actions">
                <button className="small" onClick={() => settleQuiet(q.id, true)}>
                  Mark ghosted
                </button>
                <button className="ghost small" onClick={() => settleQuiet(q.id, false)}>
                  Not yet
                </button>
              </div>
            </div>
          ))}
        </Modal>
      )}
      <div className="toolbar">
        <div className="input-icon">
          <Icon name="search" />
          <input placeholder="Search company, role, location…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select value={roleType} onChange={(e) => setRoleType(e.target.value)}>
          <option value="">All role types</option>
          {ROLE_TYPES.map((r) => (
            <option key={r} value={r}>
              {label(r)}
            </option>
          ))}
        </select>
        <label className="check">
          <input type="checkbox" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} /> Show closed
        </label>
      </div>
      {error && (
        <div className="error" onClick={() => setError(null)}>
          {error}
        </div>
      )}
      <div className="board">
        {ACTIVE.map((s) => column(s, label(s), byStatus[s] ?? [], s))}
        {showClosed && column('rejected', 'Closed', closed, 'rejected')}
      </div>
      {apps.length === 0 && !q && !roleType && (
        <p className="muted hint">
          No applications yet. Add your first one, then drag cards between columns as things move. Adding an interview round
          moves a card forward on its own.
        </p>
      )}
      {adding && (
        <Modal title="Add application" onClose={() => setAdding(false)}>
          <ApplicationForm resumes={resumes} submitLabel="Add" onSubmit={create} onCancel={() => setAdding(false)} />
        </Modal>
      )}
    </div>
  )
}

function AppCard({ app }: { app: Application }) {
  const due = [
    app.deadline && { what: 'Deadline', n: daysUntil(app.deadline) },
    app.follow_up_on && { what: 'Follow up', n: daysUntil(app.follow_up_on) },
  ].filter(Boolean) as { what: string; n: number }[]
  const urgent = due.filter((d) => d.n <= 3 && d.n >= -7)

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
        {app.round_count > 0 && <span className="muted">{app.round_count} round{app.round_count > 1 ? 's' : ''}</span>}
        {CLOSED.includes(app.status) && <span className="tag">{label(app.status)}</span>}
      </div>
      {urgent.map((d) => (
        <div key={d.what} className={`due ${d.n < 0 ? 'late' : ''}`}>
          {d.what} {relDays(d.n)}
        </div>
      ))}
    </Link>
  )
}
