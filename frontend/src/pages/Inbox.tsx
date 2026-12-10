import { useCallback, useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, label } from '../api'
import type { Application, GmailStatus, InboxEmail } from '../api'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import { EmptyState, PageHeader, Skeleton, Spinner } from '../components/ui'
import { fmtDateTime, safeHref } from '../util'

const FILTERS = ['all', 'application_received', 'oa_invite', 'interview_invite', 'offer', 'rejection', 'recruiter', 'job_alert'] as const

export default function Inbox() {
  const toast = useToast()
  const nav = useNavigate()
  const [emails, setEmails] = useState<InboxEmail[] | null>(null)
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [apps, setApps] = useState<Application[]>([])
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('all')
  const [syncing, setSyncing] = useState(false)
  const [linking, setLinking] = useState<number | null>(null)

  const load = useCallback(() => {
    api.emails(filter === 'all' ? {} : { category: filter }).then(setEmails).catch((e) => toast.error(e.message))
  }, [filter, toast])
  useEffect(load, [load])
  useEffect(() => {
    api.gmailStatus().then(setGmail).catch(() => {})
    api.listApplications().then(setApps).catch(() => {})
  }, [])

  const syncAll = async () => {
    if (!gmail) return
    setSyncing(true)
    try {
      for (const a of gmail.accounts.filter((x) => x.status !== 'reauth')) {
        const r = await api.gmailSync(a.id)
        toast.success(`${a.email}: ${r.new} new email${r.new === 1 ? '' : 's'}${r.updated ? ` · ${r.updated} updates` : ''}${r.created ? ` · ${r.created} new applications` : ''}`)
        r.errors.forEach((e) => toast.error(e))
      }
      load()
      setGmail(await api.gmailStatus())
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setSyncing(false)
    }
  }

  const relink = async (em: InboxEmail, appId: number | null) => {
    try {
      const updated = await api.updateEmail(em.id, { application_id: appId })
      setEmails((xs) => xs?.map((x) => (x.id === em.id ? updated : x)) ?? null)
      setLinking(null)
      toast.success(appId ? 'Linked' : 'Unlinked')
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const connected = (gmail?.accounts.length ?? 0) > 0
  const needsReauth = gmail?.accounts.filter((a) => a.status === 'reauth') ?? []

  return (
    <div className="wide">
      <PageHeader
        title="Inbox"
        subtitle="Job emails from your connected inboxes, what each one was recognised as, and what it changed."
        actions={
          connected && (
            <button className="primary" onClick={syncAll} disabled={syncing}>
              {syncing ? <Spinner /> : <Icon name="refresh" />} {syncing ? 'Syncing…' : 'Sync now'}
            </button>
          )
        }
      />
      {needsReauth.length > 0 && (
        <div className="warn-box">
          {needsReauth.map((a) => a.email).join(', ')} needs reconnecting (Google ended the connection: a Google app still in Testing mode does this after 7 days, and so
          does a password change).{' '}
          <Link to="/settings?tab=connections">Reconnect</Link>
        </div>
      )}
      {gmail && !connected ? (
        <EmptyState icon="inbox" title="Connect Gmail to track applications automatically"
          action={<button className="primary" onClick={() => nav('/settings?tab=connections')}>Connect Gmail</button>}>
          Confirmations, assessment invites, interview invites, rejections and offers update your pipeline on their own. Only
          job-related emails are read.
        </EmptyState>
      ) : (
        <>
          <div className="filter-row">
            {FILTERS.map((f) => (
              <button key={f} className={`filter ${filter === f ? 'on' : ''}`} onClick={() => setFilter(f)}>
                {f === 'all' ? 'All' : label(f)}
              </button>
            ))}
          </div>
          {emails === null ? (
            <Skeleton rows={5} />
          ) : emails.length === 0 ? (
            <EmptyState icon="inbox" title="No job emails yet">
              Sync runs every 15 minutes while the backend is running, or press Sync now.
            </EmptyState>
          ) : (
            <div className="list">
              {emails.map((em) => (
                <div key={em.id} className="card item" style={{ opacity: em.ignored ? 0.55 : 1 }}>
                  <div className="item-main">
                    <div className="item-title">
                      <span className={`tag k-${em.category}`}>{label(em.category)}</span>
                      {em.subject || '(no subject)'}
                    </div>
                    <div className="item-sub">
                      <span>
                        {em.from_name || em.from_email}
                        {'\u00a0· '}
                        {fmtDateTime(em.received_at + 'Z')}
                        {'\u00a0· '}
                        {em.account_email}
                      </span>
                      {em.processed_by === 'ai' && (
                        <span title="Classified by AI">
                          <Icon name="sparkle" size={12} />
                        </span>
                      )}
                    </div>
                    <div className="item-body muted clamp">{em.details.summary || em.snippet}</div>
                    <div className="item-sub" style={{ marginTop: 8 }}>
                      {em.application_id ? (
                        <Link to={`/applications/${em.application_id}`}>
                          <Icon name="link" size={13} /> {em.application_label}
                        </Link>
                      ) : (
                        <span>Not linked to an application</span>
                      )}
                      {em.action && <span>· {em.action}</span>}
                      {safeHref(em.details.link) && (
                        <a href={safeHref(em.details.link)} target="_blank" rel="noreferrer noopener">
                          · Open link <Icon name="external" size={12} />
                        </a>
                      )}
                    </div>
                    {linking === em.id && (
                      <div className="row" style={{ marginTop: 10 }}>
                        <select defaultValue={em.application_id ?? ''} onChange={(e) => relink(em, e.target.value ? Number(e.target.value) : null)}>
                          <option value="">— Not linked —</option>
                          {apps.map((a) => (
                            <option key={a.id} value={a.id}>
                              {a.company} — {a.role}
                            </option>
                          ))}
                        </select>
                        <button className="ghost small" onClick={() => setLinking(null)}>
                          Cancel
                        </button>
                      </div>
                    )}
                  </div>
                  <div className="item-actions">
                    <button className="ghost small" onClick={() => setLinking(linking === em.id ? null : em.id)}>
                      <Icon name="link" size={14} /> Link
                    </button>
                    <button
                      className="ghost small"
                      onClick={() => nav(`/outreach?reply=${em.id}`)}
                      disabled={em.category === 'job_alert'}
                      title="Draft a reply"
                    >
                      <Icon name="send" size={14} /> Reply
                    </button>
                    <button
                      className="ghost small"
                      onClick={() => api.updateEmail(em.id, { ignored: !em.ignored }).then(load).catch((e) => toast.error(e.message))}
                    >
                      {em.ignored ? 'Unhide' : 'Hide'}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  )
}
