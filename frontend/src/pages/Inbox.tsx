import { useCallback, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, label, syncSummary } from '../api'
import type { InboxEmail } from '../api'
import { ExternalLink } from '../components/ExternalLink'
import { useToast } from '../components/Feedback'
import { Options } from '../components/form'
import Icon from '../components/Icon'
import { EmptyState, Filters, PageHeader, Skeleton, Spinner } from '../components/ui'
import { idOrNull, useAction, useLoad } from '../hooks'
import { fmtUtc, safeHref, SEP } from '../util'

const FILTERS = ['all', 'application_received', 'oa_invite', 'interview_invite', 'offer', 'rejection', 'recruiter', 'job_alert'] as const

export default function Inbox() {
  const toast = useToast()
  const nav = useNavigate()
  const { data: gmail, reload: loadGmail } = useLoad(api.gmailStatus, 'quiet')
  const { data: apps } = useLoad(api.listApplications, 'quiet')
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>('all')
  const { run, isBusy } = useAction()
  const syncing = isBusy('sync')
  const [linking, setLinking] = useState<number | null>(null)

  const ask = useCallback(() => api.emails(filter === 'all' ? {} : { category: filter }), [filter])
  const { data: emails, setData: setEmails, reload: load } = useLoad(ask)

  const syncAll = () =>
    run(async () => {
      for (const a of gmail?.accounts.filter((x) => x.status !== 'reauth') ?? []) {
        const r = await api.gmailSync(a.id)
        toast.success(syncSummary(r))
        r.errors.forEach((e) => toast.error(e))
      }
      load()
      loadGmail()
    }, 'sync')

  const relink = (em: InboxEmail, appId: number | null) =>
    run(async () => {
      const updated = await api.updateEmail(em.id, { application_id: appId })
      setEmails((xs) => xs?.map((x) => (x.id === em.id ? updated : x)) ?? null)
      setLinking(null)
      toast.success(appId ? 'Linked' : 'Unlinked')
    }, em.id)
  const hide = (em: InboxEmail) =>
    run(async () => {
      await api.updateEmail(em.id, { ignored: !em.ignored })
      load()
    }, em.id)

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
          <Filters of={FILTERS.map((f) => [f, f === 'all' ? 'All' : label(f)])} value={filter} onChange={setFilter} />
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
                        {[em.from_name || em.from_email, fmtUtc(em.received_at), em.account_email].join(SEP)}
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
                      {safeHref(em.details.link) && <ExternalLink href={em.details.link} icon>· Open link</ExternalLink>}
                    </div>
                    {linking === em.id && (
                      <div className="row" style={{ marginTop: 10 }}>
                        <select defaultValue={em.application_id ?? ''} onChange={(e) => relink(em, idOrNull(e.target.value))}>
                          <Options of={apps?.map((a) => [a.id, `${a.company} — ${a.role}`]) ?? []} none="— Not linked —" />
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
                    <button className="ghost small" onClick={() => hide(em)}>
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
