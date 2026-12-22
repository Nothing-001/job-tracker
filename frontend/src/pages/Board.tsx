import { useCallback, useEffect, useMemo, useState } from 'react'
import type { DragEvent } from 'react'
import { api, label, ROLE_TYPES } from '../api'
import type { Application, ApplicationFields, Resume, Status } from '../api'
import ApplicationForm from '../components/application/ApplicationForm'
import { AppCard } from '../components/board/AppCard'
import { QuietApplications } from '../components/board/QuietApplications'
import { SummaryStrip } from '../components/board/SummaryStrip'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { PageHeader } from '../components/ui'
import { useAction, useLoad, useSettled } from '../hooks'

const NONE: Application[] = []
const ACTIVE: Status[] = ['wishlist', 'applied', 'oa', 'interviewing', 'offer']
const CLOSED: Status[] = ['rejected', 'withdrawn', 'ghosted']

export default function Board() {
  const toast = useToast()
  const { run } = useAction()
  const [resumes, setResumes] = useState<Resume[]>([])
  const [q, setQ] = useState('')
  const [roleType, setRoleType] = useState('')
  const [showClosed, setShowClosed] = useState(false)
  const [adding, setAdding] = useState(false)
  const [dragOver, setDragOver] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  const search = useSettled(q)
  const ask = useCallback(() => api.listApplications({ q: search, role_type: roleType }), [search, roleType])
  const { data, setData: setApps, reload: load } = useLoad(ask, setError)
  const apps = data ?? NONE

  useEffect(() => {
    api.listResumes().then(setResumes).catch(() => {})
  }, [])

  const byStatus = useMemo(() => {
    const m: Record<string, Application[]> = {}
    for (const a of apps) (m[a.status] ??= []).push(a)
    return m
  }, [apps])
  const closed = CLOSED.flatMap((s) => byStatus[s] ?? [])

  const move = async (id: number, status: Status) => {
    const prev = apps
    setApps((xs) => xs && xs.map((a) => (a.id === id ? { ...a, status } : a)))
    if (await run(() => api.updateApplication(id, { status }), `${id} ${status}`)) load()
    else setApps(prev)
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
      <SummaryStrip apps={apps} />
      <QuietApplications apps={apps} onGhosted={load} />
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
      {data?.length === 0 && !q && !roleType && (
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
