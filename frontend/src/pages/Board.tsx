import { useMemo, useState } from 'react'
import type { DragEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, label, ROLE_TYPES } from '../api'
import type { Application, ApplicationFields, Status } from '../api'
import ApplicationForm from '../components/application/ApplicationForm'
import { AppCard } from '../components/board/AppCard'
import { QuietApplications } from '../components/board/QuietApplications'
import { SummaryStrip } from '../components/board/SummaryStrip'
import { useToast } from '../components/Feedback'
import { Check, Options } from '../components/form'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { PageHeader, Skeleton } from '../components/ui'
import { useAction, useLoad, useSettled } from '../hooks'
import { kept, useHere } from '../kept'
import { glides } from '../motion'

const applications = kept('applications', (q: string, role_type: string) => api.listApplications({ q, role_type }))
const NONE: Application[] = []
const ACTIVE: Status[] = ['wishlist', 'applied', 'oa', 'interviewing', 'offer']
const CLOSED: Status[] = ['rejected', 'withdrawn', 'ghosted']

export default function Board() {
  const toast = useToast()
  const { run } = useAction()
  const [q, setQ] = useHere('q', '')
  const [roleType, setRoleType] = useHere('role', '')
  const [showClosed, setShowClosed] = useHere('closed', false)
  const [adding, setAdding] = useState(false)
  const [dragOver, setDragOver] = useState<string | null>(null)

  const search = useSettled(q)
  const { data, setData: setApps, reload: load, error } = useLoad(applications(search, roleType), 'inline')
  const { data: resumes } = useLoad(api.listResumes, 'quiet')
  const apps = data ?? NONE

  const byStatus = useMemo(() => {
    const m: Record<string, Application[]> = {}
    for (const a of apps) (m[a.status] ??= []).push(a)
    return m
  }, [apps])
  const closed = CLOSED.flatMap((s) => byStatus[s] ?? [])
  const empty = data && !ACTIVE.some((s) => byStatus[s]) && !(showClosed && closed.length > 0)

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
      <div className="cards" ref={glides}>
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
    <div ref={glides}>
      <PageHeader
        title="Pipeline"
        actions={
          <button className="primary" onClick={() => setAdding(true)}>
            <Icon name="plus" /> Add application
          </button>
        }
      />
      <SummaryStrip apps={data} />
      <QuietApplications apps={apps} onGhosted={load} />
      <div className="toolbar">
        <div className="input-icon">
          <Icon name="search" />
          <input placeholder="Search company, role, location…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        <select value={roleType} onChange={(e) => setRoleType(e.target.value)}>
          <Options of={ROLE_TYPES} none="All role types" />
        </select>
        <Check checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)}>Show closed</Check>
      </div>
      {error && (
        <div className="error" onClick={load} title="Press to try again">
          {error}
        </div>
      )}
      {data ? (
        <div className="board">
          {ACTIVE.map((s) => column(s, label(s), byStatus[s] ?? [], s))}
          {showClosed && column('rejected', 'Closed', closed, 'rejected')}
        </div>
      ) : (
        !error && <Skeleton />
      )}
      {empty && (
        <p className="muted hint">
          {q || roleType ? 'No application matches.'
            : closed.length > 0 ? 'Nothing in progress. Show closed lists the applications that are over.'
              : (
                <>
                  No applications yet. To find jobs, add <Link to="/resumes">your resume</Link>, say{' '}
                  <Link to="/settings?tab=search">what you're looking for</Link>, and press Check now in <Link to="/discover">Discover</Link>. Or add an
                  application that you've already sent.
                </>
              )}
        </p>
      )}
      {adding && (
        <Modal title="Add application" onClose={() => setAdding(false)}>
          <ApplicationForm resumes={resumes ?? []} submitLabel="Add" onSubmit={create} onCancel={() => setAdding(false)} />
        </Modal>
      )}
    </div>
  )
}
