import { useCallback, useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { STATUSES, api, label } from '../api'
import type { ApplicationFields, AutofillResult, AutofillStatus, InboxEmail, Resume, Status } from '../api'
import AIAssistant from '../components/AIAssistant'
import ApplicationForm from '../components/ApplicationForm'
import { useConfirm, useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import RoundEditor from '../components/RoundEditor'
import type { RoundDraft } from '../components/RoundEditor'
import { Spinner } from '../components/ui'
import { useLoad, usePolling } from '../hooks'
import { fmtDate, fmtDateTime, fmtUtc, safeHref } from '../util'
import { ExternalLink } from '../components/ExternalLink'

const FILL_WAIT = 3 * 60_000 // how long the page waits for the browser to finish filling a form

interface FillState {
  message: string
  warnings: string[]
  result: AutofillResult | null
  waiting: boolean
}

/** A page of its own per application (the key), so nothing of the last one, or on its way for it, shows on the next. */
export default function ApplicationPage() {
  const id = Number(useParams().id)
  return <Details key={id} id={id} />
}

function Details({ id }: { id: number }) {
  const nav = useNavigate()
  const toast = useToast()
  const confirm = useConfirm()
  const [resumes, setResumes] = useState<Resume[]>([])
  const [emails, setEmails] = useState<InboxEmail[]>([])
  const [autofill, setAutofill] = useState<AutofillStatus | null>(null)
  const [fill, setFill] = useState<FillState | null>(null)
  const [filledSince, setFilledSince] = useState(0)
  const [editing, setEditing] = useState(false)
  const [addingRound, setAddingRound] = useState(false)
  const [editingRound, setEditingRound] = useState<number | null>(null)
  const [error, setError] = useState<string | null>(null)
  const ask = useCallback(() => api.getApplication(id), [id])
  const { data: app, setData: setApp, reload: load } = useLoad(ask, setError)

  useEffect(() => {
    api.listResumes().then(setResumes).catch(() => {})
    api.emails({ application_id: id, include_other: true }).then(setEmails).catch(() => {})
    api.autofillStatus().then(setAutofill).catch(() => {})
  }, [id])

  const filling = usePolling({
    ask: () => api.autofillResult(id),
    every: 3000,
    settled: (r) => {
      const done = r.status === 'done'
      const over = done || Date.now() - filledSince > FILL_WAIT
      if (over) setFill((f) => f && { ...f, result: done ? r : f.result, waiting: false })
      return over
    },
    failed: () => setFill((f) => f && { ...f, waiting: false }),
  })

  if (error && !app) return <div className="error">{error}</div>
  if (!app)
    return (
      <div className="center" style={{ minHeight: 200 }}>
        <Spinner label="Loading…" />
      </div>
    )

  const run = async <T,>(fn: () => Promise<T>, ok?: string) => {
    try {
      const r = await fn()
      if (ok) toast.success(ok)
      return r
    } catch (e) {
      toast.error((e as Error).message)
      return undefined
    }
  }
  const setStatus = async (status: Status) => {
    const updated = await run(() => api.updateApplication(id, { status }))
    if (updated) setApp(updated)
  }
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
    try {
      await api.deleteApplication(id)
      toast.success('Application deleted')
      nav('/')
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  const addRound = async (d: RoundDraft) => {
    await api.addRound(id, d)
    setAddingRound(false)
    load()
  }
  const saveRound = (roundId: number) => async (d: RoundDraft) => {
    await api.updateRound(roundId, d)
    setEditingRound(null)
    load()
  }
  const deleteRound = (roundId: number) => async () => {
    if (!(await confirm({ title: 'Delete this round?', confirmLabel: 'Delete', danger: true }))) return
    await run(() => api.deleteRound(roundId))
    setEditingRound(null)
    load()
  }

  const canFill = !!autofill && autofill.enabled && autofill.playwright_installed && autofill.is_owner
  const fillBlocked = !autofill
    ? 'Checking…'
    : !autofill.enabled
      ? 'Form filling is turned off on this server.'
      : !autofill.is_owner
        ? "Form filling works only for this computer's owner account."
        : !autofill.playwright_installed
          ? 'Install Playwright first (see Settings → Connections).'
          : !app.job_url
            ? 'Add the job link (Edit) first.'
            : ''

  const startFill = async () => {
    const r = await run(() => api.autofill(id, app.resume_version_id))
    if (!r) return
    setFill({ message: r.message, warnings: r.warnings, result: null, waiting: true })
    setFilledSince(Date.now())
    load()
    filling.start()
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
          <button className="primary" onClick={startFill} disabled={!canFill || !app.job_url} title={fillBlocked || 'Open the form in a browser and fill it in'}>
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

      {fill && (
        <div className="card autofill-card" role="status">
          <div className="section-head">
            <h2>
              <Icon name="bolt" size={16} /> Application form
            </h2>
            <button className="icon-btn" onClick={() => setFill(null)} aria-label="Close">
              <Icon name="x" size={14} />
            </button>
          </div>
          <p style={{ marginTop: 0 }}>{fill.message}</p>
          {fill.warnings.map((w) => (
            <div key={w} className="warn-box">
              {w}
            </div>
          ))}
          {fill.waiting && <Spinner label="Waiting for the browser to finish filling…" />}
          {fill.result && (
            <div className="facts">
              {fill.result.error ? (
                <div className="error">{fill.result.error}</div>
              ) : (
                <div className="info-box">
                  Filled {fill.result.filled ?? 0} field{fill.result.filled === 1 ? '' : 's'} so far. While the browser window is open
                  it fills each new step as it appears. Review everything, then click Next and Submit yourself.
                </div>
              )}
              {!!fill.result.needs_input?.length && (
                <div>
                  <b>Needs you</b> (outlined in orange):
                  <ul className="plain">
                    {fill.result.needs_input.map((n) => (
                      <li key={n}>{n}</li>
                    ))}
                  </ul>
                </div>
              )}
              {!!fill.result.left_alone?.length && (
                <div className="muted small-text">
                  <Icon name="shield" size={13} /> Left for you on purpose: {fill.result.left_alone.join(', ')}
                </div>
              )}
              {app.status === 'wishlist' && (
                <div className="actions" style={{ justifyContent: 'flex-start' }}>
                  <button className="primary small" onClick={() => setStatus('applied')}>
                    I submitted it: mark as Applied
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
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

        <div className="card">
          <div className="section-head">
            <h2>Rounds</h2>
            {!addingRound && (
              <button className="primary small" onClick={() => setAddingRound(true)}>
                <Icon name="plus" size={14} /> Add round
              </button>
            )}
          </div>
          {addingRound && <RoundEditor onSave={addRound} onCancel={() => setAddingRound(false)} />}
          {app.rounds.length === 0 && !addingRound && (
            <p className="muted">No rounds yet. Log the OA or first interview here; the status moves forward on its own.</p>
          )}
          <ol className="rounds">
            {app.rounds.map((r) =>
              editingRound === r.id ? (
                <li key={r.id}>
                  <RoundEditor initial={r} onSave={saveRound(r.id)} onCancel={() => setEditingRound(null)} onDelete={deleteRound(r.id)} />
                </li>
              ) : (
                <li
                  key={r.id}
                  className="round"
                  tabIndex={0}
                  onClick={() => setEditingRound(r.id)}
                  onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && (e.preventDefault(), setEditingRound(r.id))}
                >
                  <div className="round-top">
                    <strong>{r.title || label(r.round_type)}</strong>
                    {r.title && <span className="tag">{label(r.round_type)}</span>}
                    <span className={`tag o-${r.outcome}`}>{label(r.outcome)}</span>
                    <span className="muted right">{fmtDateTime(r.scheduled_at)}</span>
                  </div>
                  {r.struggled_topics.length > 0 && (
                    <div className="topics">
                      {r.struggled_topics.map((t) => (
                        <span key={t} className="topic">
                          {t}
                        </span>
                      ))}
                    </div>
                  )}
                  {r.questions && <pre className="questions">{r.questions}</pre>}
                  {r.notes && <p className="muted small-text">{r.notes}</p>}
                </li>
              ),
            )}
          </ol>
        </div>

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
