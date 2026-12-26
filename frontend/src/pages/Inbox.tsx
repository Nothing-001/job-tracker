import { Link, useNavigate } from 'react-router-dom'
import { api, label, syncSummary } from '../api'
import type { InboxEmail } from '../api'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import { EmailRow } from '../components/inbox/EmailRow'
import { EmptyState, Filters, PageHeader, Skeleton, Spinner } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { kept, useHere } from '../kept'
import { glides } from '../motion'

const KINDS = ['application_received', 'oa_invite', 'interview_invite', 'offer', 'rejection', 'recruiter'] as const
const FILTERS = [['updates', 'Updates'], ['job_alert', 'Job alerts'], ...KINDS.map((k) => [k, label(k)] as const)] as const
const PAGE = 20

type Filter = (typeof FILTERS)[number][0]
const listed = kept('emails', (filter: Filter) => api.emails(filter === 'updates' ? {} : { category: filter }))
const inboxes = kept('inboxes', api.gmailStatus)

export default function Inbox() {
  const toast = useToast()
  const nav = useNavigate()
  const { data: gmail, reload: loadGmail } = useLoad(inboxes(), 'quiet')
  const { data: apps } = useLoad(api.listApplications, 'quiet')
  const [filter, setFilter] = useHere<Filter>('filter', 'updates')
  const [shown, setShown] = useHere('shown', PAGE)
  const { run, isBusy } = useAction()
  const syncing = isBusy('sync')

  const { data: emails, setData: setEmails, reload: load } = useLoad(listed(filter))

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
      toast.success(appId ? 'Linked' : 'Unlinked')
    }, em.id)
  const hide = (em: InboxEmail) =>
    run(async () => {
      await api.updateEmail(em.id, { ignored: !em.ignored })
      load()
    }, em.id)

  const show = (which: Filter) => {
    setFilter(which)
    setShown(PAGE)
  }

  const connected = (gmail?.accounts.length ?? 0) > 0
  const needsReauth = gmail?.accounts.filter((a) => a.status === 'reauth') ?? []

  return (
    <div className="wide" ref={glides}>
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
          <Link to="/settings?tab=gmail">Reconnect</Link>
        </div>
      )}
      {gmail && !connected ? (
        <EmptyState icon="inbox" title="Connect Gmail to track applications automatically"
          action={<button className="primary" onClick={() => nav('/settings?tab=gmail')}>Connect Gmail</button>}>
          Confirmations, assessment invites, interview invites, rejections and offers update your pipeline on their own. Only
          job-related emails are read.
        </EmptyState>
      ) : (
        <>
          <Filters of={FILTERS} value={filter} onChange={show} />
          {emails === null ? (
            <Skeleton rows={5} />
          ) : emails.length === 0 ? (
            <EmptyState icon="inbox" title="Nothing here yet">
              Your inboxes are read every 15 minutes while the app runs, or when you press Sync now.
            </EmptyState>
          ) : (
            <>
              <div className="list" ref={glides}>
                {emails.slice(0, shown).map((em) => (
                  <EmailRow key={em.id} em={em} apps={apps ?? []} onLink={relink} onHide={hide} />
                ))}
              </div>
              {emails.length > shown && (
                <button className="show-more" onClick={() => setShown(shown + PAGE)}>
                  Show {Math.min(PAGE, emails.length - shown)} more <span className="muted">({emails.length - shown} left)</span>
                </button>
              )}
            </>
          )}
        </>
      )}
    </div>
  )
}
