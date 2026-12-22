import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, label, STATUSES } from '../api'
import type { ApplicationFields, InboxEmail, Resume, Status } from '../api'
import AIAssistant from '../components/application/AIAssistant'
import ApplicationForm from '../components/application/ApplicationForm'
import { FillCard } from '../components/application/FillCard'
import { Rounds } from '../components/application/Rounds'
import { useFormFilling } from '../components/application/useFormFilling'
import { ExternalLink } from '../components/ExternalLink'
import { useConfirm, useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { Spinner } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { fmtDate, fmtUtc, safeHref } from '../util'

/** A page of its own per application (the key), so nothing of the last one, or on its way for it, shows on the next. */
export default function ApplicationPage() {
  const id = Number(useParams().id)
  return <Details key={id} id={id} />
}

function Details({ id }: { id: number }) {
  const nav = useNavigate()
  const toast = useToast()
  const confirm = useConfirm()
  const { run } = useAction()
  const [resumes, setResumes] = useState<Resume[]>([])
  const [emails, setEmails] = useState<InboxEmail[]>([])
  const [editing, setEditing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const ask = useCallback(() => api.getApplication(id), [id])
  const { data: app, setData: setApp, reload: load } = useLoad(ask, setError)
  const filling = useFormFilling(app, load)

  useEffect(() => {
    api.listResumes().then(setResumes).catch(() => {})
    api.emails({ application_id: id, include_other: true }).then(setEmails).catch(() => {})
  }, [id])

  if (error && !app) return <div className="error">{error}</div>
  if (!app)
    return (
      <div className="center" style={{ minHeight: 200 }}>
        <Spinner label="Loading…" />
      </div>
    )

  const setStatus = (status: Status) => run(async () => setApp(await api.updateApplication(id, { status })), 'status')
  const save = async (v: ApplicationFields) => {
    setApp(await api.updateApplication(id, v))
    setEditing(false)
    toast.success('Saved')
  }
  const remove = async () => {
    const ok = await confirm({
      title: `Delete ${app.company} – ${app.role}?`,
      message: 'This also deletes its rounds and timeline. Emails stay in your inbox view.',
      confirmLabel: 'Delete',
      danger: true,
    })
    if (!ok) return
    run(async () => {
      await api.deleteApplication(id)
      toast.success('Application deleted')
      nav('/')
    }, 'delete')
  }
  return (
    <div className="detail">
      <Link to="/" className="back">
        <Icon name="arrowLeft" size={16} /> Pipeline
      </Link>
      <div className="detail-head">
        <div>
          <h1>{app.company}</h1>
          <div className="muted">
            {app.role} · {label(app.role_type)}
            {app.location && ` · ${app.location}`}
          </div>
        </div>
        <div className="head-actions">
          <select value={app.status} onChange={(e) => setStatus(e.target.value as Status)} className={`status-select s-${app.status}`} aria-label="Status">
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {label(s)}
              </option>
            ))}
          </select>
          {app.status === 'wishlist' && (
            <button onClick={() => setStatus('applied')} title="You submitted the application">
              <Icon name="check" size={15} /> Mark applied
            </button>
          )}
          <button className="primary" onClick={filling.start} disabled={!!filling.blocked || filling.busy} title={filling.blocked || 'Open the form in a browser and fill it in'}>
            <Icon name="bolt" size={15} /> Fill application
          </button>
          <button onClick={() => nav(`/outreach?compose=1&application=${id}&kind=${app.status === 'wishlist' ? 'referral_request' : 'follow_up'}`)}>
            <Icon name="mail" size={15} /> Draft email
          </button>
          <button className="ghost" onClick={() => setEditing(true)} aria-label="Edit">
            <Icon name="edit" size={15} /> Edit
          </button>
          <button className="ghost danger" onClick={remove} aria-label="Delete">
            <Icon name="trash" size={15} />
          </button>
        </div>
      </div>

      {filling.fill && (
        <FillCard fill={filling.fill} onClose={filling.close} onSubmitted={app.status === 'wishlist' ? () => setStatus('applied') : undefined} />
      )}

      <div className="detail-grid">
        <div className="stack-col">
          <div className="card facts">
            <Fact k="Source" v={label(app.source)} />
            <Fact k="Resume" v={app.resume_name ?? '—'} />
            <Fact
              k="Applied"
              v={
                app.applied_on || app.status === 'wishlist' ? (
                  fmtDate(app.applied_on)
                ) : (
                  <button className="link small-text" onClick={() => setEditing(true)} title="The date you applied isn't recorded">
                    Add the date
                  </button>
                )
              }
            />
            <Fact k="Deadline" v={fmtDate(app.deadline)} />
            <Fact k="Follow up" v={fmtDate(app.follow_up_on)} />
            <Fact
              k="Job post"
              v={
                safeHref(app.job_url) ? (
                  <ExternalLink href={app.job_url}>
                    Open <Icon name="external" size={12} />
                  </ExternalLink>
                ) : (
                  '—'
                )
              }
            />
            {app.notes && <p className="notes">{app.notes}</p>}
            <details className="jd">
              <summary>{app.jd_text ? 'Job description' : 'No job description yet'}</summary>
              {app.jd_text ? <p className="notes">{app.jd_text}</p> : <p className="muted">Add it via Edit to unlock tailoring and prep.</p>}
            </details>
          </div>
          <div className="card">
            <div className="section-head">
              <h2>Emails</h2>
              <Link to="/inbox" className="small-text">
                Inbox
              </Link>
            </div>
            {emails.length === 0 ? (
              <p className="muted small-text" style={{ margin: 0 }}>
                Emails about this application show up here once Gmail is connected.
              </p>
            ) : (
              <ul className="mini-list">
                {emails.slice(0, 8).map((e) => (
                  <li key={e.id}>
                    <span className={`tag k-${e.category}`}>{label(e.category)}</span>
                    <span className="grow">
                      {e.subject || '(no subject)'}
                      <span className="muted small-text" style={{ display: 'block' }}>
                        {e.from_name || e.from_email} · {fmtUtc(e.received_at)}
                      </span>
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>

        <Rounds app={app} onChanged={load} />

        <div className="card">
          <h2>Timeline</h2>
          <ul className="timeline">
            {[...app.events].reverse().map((e) => (
              <li key={e.id}>
                <span className="muted">{fmtUtc(e.created_at)}</span> {e.detail}
              </li>
            ))}
          </ul>
        </div>
      </div>

      <AIAssistant
        app={app}
        resumes={resumes}
        onChanged={() => {
          load()
          api.listResumes().then(setResumes).catch(() => {})
        }}
      />

      {editing && (
        <Modal title="Edit application" onClose={() => setEditing(false)}>
          <ApplicationForm initial={app} resumes={resumes} submitLabel="Save" onSubmit={save} onCancel={() => setEditing(false)} />
        </Modal>
      )}
    </div>
  )
}

function Fact({ k, v }: { k: string; v: ReactNode }) {
  return (
    <div className="fact">
      <span className="muted">{k}</span>
      <span>{v}</span>
    </div>
  )
}
