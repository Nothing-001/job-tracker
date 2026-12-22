import { useCallback, useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { Posting, PostingQuery, RefreshStatus, SourcesData } from '../api'
import { ImportModal } from '../components/discover/ImportModal'
import { PostingRow } from '../components/discover/PostingRow'
import { SourcesView } from '../components/discover/SourcesView'
import type { From, View } from '../components/discover/types'
import { PAGE, useJobPages } from '../components/discover/useJobPages'
import type { JobPages } from '../components/discover/useJobPages'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import RateJobs from '../components/RateJobs'
import { EmptyState, PageHeader, Skeleton, Spinner, Tabs } from '../components/ui'
import { usePolling, useSettled } from '../hooks'
import { ago, fmtUtc, utcTime } from '../util'

const VIEWS: { k: View; label: string }[] = [
  { k: 'new', label: 'New' },
  { k: 'saved', label: 'Saved' },
  { k: 'added', label: 'In pipeline' },
  { k: 'dismissed', label: 'Dismissed' },
  { k: 'closed', label: 'Closed' },
  { k: 'unverified', label: 'Unverified' },
  { k: 'sources', label: 'Sources' },
  { k: 'rate', label: 'Rate' },
]

export default function Discover() {
  const toast = useToast()
  const nav = useNavigate()
  const [params] = useSearchParams()
  // An alert about the sources links straight to their tab (/discover?view=sources).
  const [view, setView] = useState<View>(() => VIEWS.find((v) => v.k === params.get('view'))?.k ?? 'new')
  const [sources, setSources] = useState<SourcesData | null>(null)
  const [minScore, setMinScore] = useState<number | null>(null)
  const [q, setQ] = useState('')
  const [from, setFrom] = useState<From>('all')
  const [run, setRun] = useState<RefreshStatus | null>(null)
  const [importing, setImporting] = useState(false)
  const [sort, setSort] = useState<'match' | 'pay' | 'newest'>('match')
  const [aiReady, setAiReady] = useState(false)
  const [googleReady, setGoogleReady] = useState(false)
  const [aiPerRun, setAiPerRun] = useState(12)
  const [estimating, setEstimating] = useState<number | null>(null)
  const [showWaiting, setShowWaiting] = useState(false)
  const [stale, setStale] = useState(false) // last check over a day ago: the app wasn't running

  // ---- what's listed. The server sorts, filters and counts, so it's over every job on the tab, not one page of them.
  const search = useSettled(q)
  const min = useSettled(minScore) ?? minScore // null until your settings have loaded
  const query = useMemo<PostingQuery | null>(() => {
    if (view === 'sources' || view === 'rate' || (view === 'new' && min === null)) return null
    return { status: view, q: search, origin: from === 'all' ? undefined : from, sort, min_score: view === 'new' ? (min ?? 0) : undefined }
  }, [view, search, from, sort, min])
  // With AI on, keyword scores rarely reach the minimum: postings the AI hasn't reviewed yet wait in their own
  // group instead of disappearing. Reviewed ones below the minimum stay behind the slider, and so do jobs asking for
  // more experience than your level, which the AI doesn't review (their score would be capped below it anyway).
  const waitingQuery = useMemo<PostingQuery | null>(
    () => (query && view === 'new' && showWaiting ? { ...query, group: aiReady ? 'waiting' : 'below' } : null),
    [query, view, showWaiting, aiReady],
  )
  const matches = useJobPages(query)
  const waiting = useJobPages(waitingQuery)
  const reload = () => {
    matches.reload()
    waiting.reload()
  }
  const leaves = (p: Posting) => {
    matches.drop(p)
    waiting.drop(p)
  }
  const changes = (p: Posting) => {
    matches.change(p)
    waiting.change(p)
  }

  const loadSources = useCallback(() => {
    api
      .jobSources()
      .then((s) => {
        setSources(s)
        setStale(!!s.last_run?.ran_at && Date.now() - utcTime(s.last_run.ran_at) > 24 * 3600_000)
      })
      .catch((e) => toast.error(e.message))
  }, [toast])
  useEffect(() => {
    loadSources()
    api
      .settings()
      .then((s) => {
        setMinScore((m) => m ?? s.preferences.min_score)
        setAiPerRun(s.preferences.ai_per_run)
        setGoogleReady(s.features.jsearch)
      })
      .catch(() => setMinScore((m) => m ?? 0)) // list everything rather than nothing
    api.aiStatus().then((s) => setAiReady(s.available)).catch(() => {})
  }, [loadSources])

  // ---- a check or a review, which runs in the background on the server
  const { start: watch } = usePolling({
    ask: api.refreshStatus,
    every: 1500,
    settled: (st) => {
      setRun(st)
      if (st.state === 'running') return false
      const r = st.result
      if (st.state === 'done' && r && r.kind === 'review') {
        const n = r.ai_scored
        toast.success(n ? `The AI reviewed ${n} posting${n === 1 ? '' : 's'}` : 'Nothing was waiting for a review')
      } else if (st.state === 'done' && r && r.kind !== 'review') {
        toast.success(`Checked ${r.sources.length} sources · ${r.fetched} openings listed · ${r.added} new${r.ai_scored ? ` · ${r.ai_scored} AI-ranked` : ''}`)
        const failed = r.sources.filter((s) => !s.ok && !s.skipped).length
        if (failed) toast.info(`${failed} source${failed === 1 ? '' : 's'} couldn't be read. See the Sources tab.`)
      } else if (st.state === 'error') {
        toast.error(st.error ?? 'The check failed.')
      }
      reload()
      loadSources()
      return true
    },
    failed: (message) => {
      setRun(null)
      toast.error(message)
    },
  })
  useEffect(() => {
    // one started elsewhere: on another device, or by the schedule
    api.refreshStatus().then((st) => st.state === 'running' && watch()).catch(() => {})
  }, [watch])

  const begin = async (what: () => Promise<RefreshStatus>) => {
    try {
      setRun(await what())
      watch()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }
  const refresh = () => begin(api.refreshJobs)
  const reviewNow = () => begin(() => api.reviewJobs(12))

  // ---- what you do to one job
  const act = async (p: Posting, status: 'saved' | 'dismissed' | 'new') => {
    leaves(p)
    try {
      await api.setPostingStatus(p.id, status)
    } catch (e) {
      toast.error((e as Error).message)
      reload()
    }
  }

  // Closed jobs leave New, and Not closed takes one off the Closed list; anywhere else the row just updates.
  const markClosed = async (p: Posting, closed: boolean) => {
    const gone = (view === 'new' && closed) || (view === 'closed' && !closed)
    if (gone) leaves(p)
    try {
      const updated = await api.setPostingClosed(p.id, closed)
      if (!gone) changes(updated)
    } catch (e) {
      toast.error((e as Error).message)
      reload()
    }
  }

  // a "Still open?" answer: the row shows the job as it stands now; one that turned out open leaves the Closed tab
  const checked = (updated: Posting) => {
    if (view === 'closed' && !updated.closed_at) {
      leaves(updated)
      toast.success('Still open, so it is back in your lists.')
    } else changes(updated)
  }

  const estimate = async (p: Posting) => {
    setEstimating(p.id)
    try {
      changes(await api.estimatePay(p.id))
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setEstimating(null)
    }
  }

  const add = async (p: Posting) => {
    try {
      const app = await api.addPosting(p.id)
      toast.success(`Added ${p.company || p.title} to your pipeline`)
      nav(`/applications/${app.id}`)
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const running = run?.state === 'running'
  const lastRan = sources?.last_run?.ran_at ?? null
  const page = matches.page
  const counts = page?.counts ?? { all: 0, company: 0, alerts: 0, boards: 0 }
  const inWaiting = view !== 'new' || !page ? 0 : aiReady ? page.waiting : page.waiting + page.reviewed_below
  const reviewedBelow = view === 'new' && page && aiReady ? page.reviewed_below : 0
  const row = (p: Posting) => (
    <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} googleReady={googleReady} estimating={estimating === p.id}
      onAct={act} onClosed={markClosed} onChecked={checked} onEstimate={estimate} onAdd={add} onOpenApp={(id) => nav(`/applications/${id}`)} />
  )
  const noSources = sources !== null && sources.planned === 0

  return (
    <div className="wide">
      <PageHeader
        title="Discover"
        subtitle={
          <>
            Openings from {sources ? `${sources.planned} sources` : 'your sources'}, matched to your resume.
            {lastRan && <> Last checked {fmtUtc(lastRan)}.</>}
          </>
        }
        actions={
          <>
            <button onClick={() => setImporting(true)}>
              <Icon name="link" /> Import a job
            </button>
            <button className="primary" onClick={refresh} disabled={running}>
              {running ? <Spinner /> : <Icon name="refresh" />} {running ? 'Checking…' : 'Check now'}
            </button>
          </>
        }
      />
      {stale && !running && lastRan && (
        <div className="warn-box">
          Last checked {ago(lastRan)}. Job Tracker only looks for new openings while it's running, so press Check now to catch up.
        </div>
      )}
      {running && (
        <div className="card progress-card" role="status">
          <div className="row">
            <Spinner />
            <span className="grow">{run?.phase ?? 'Checking'}…</span>
            {!!run?.total && (
              <span className="muted small-text">
                {run.done}/{run.total}
              </span>
            )}
          </div>
          {!!run?.total && (
            <div className="progress">
              <div style={{ width: `${Math.round(((run.done ?? 0) / run.total) * 100)}%` }} />
            </div>
          )}
          <p className="muted small-text" style={{ margin: '8px 0 0' }}>
            You can leave this page; the check keeps running.
          </p>
        </div>
      )}
      <Tabs value={view} onChange={setView} tabs={VIEWS} />
      {view === 'rate' ? (
        <RateJobs />
      ) : view === 'sources' ? (
        <SourcesView data={sources} onManage={() => nav('/settings?tab=search')} />
      ) : (
        <>
          <div className="toolbar">
            <div className="input-icon">
              <Icon name="search" />
              <input placeholder="Search title, company, location" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <select value={from} onChange={(e) => setFrom(e.target.value as From)} aria-label="Where from">
              <option value="all">All sources ({counts.all})</option>
              <option value="company">Company careers sites ({counts.company})</option>
              <option value="alerts">Job-alert emails ({counts.alerts})</option>
              <option value="boards">Job boards &amp; feeds ({counts.boards})</option>
            </select>
            <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort">
              <option value="match">Best match first</option>
              <option value="pay">Highest pay first</option>
              <option value="newest">Newest first</option>
            </select>
            {view === 'new' && (
              <label className="check">
                Min score
                <input type="range" min={0} max={100} step={5} value={minScore ?? 0} onChange={(e) => setMinScore(Number(e.target.value))} style={{ width: 140 }} />
                <b style={{ width: 28 }}>{minScore ?? 0}</b>
              </label>
            )}
          </div>
          {page === null ? (
            <Skeleton rows={4} />
          ) : page.items.length === 0 && inWaiting === 0 ? (
            view === 'new' && noSources ? (
              <EmptyState icon="compass" title="Choose where to look" action={<button className="primary" onClick={() => nav('/settings?tab=search')}>Set up job search</button>}>
                Pick companies, careers sites and job boards in Settings. Job-alert emails from LinkedIn, Naukri, Internshala and
                others also land here once Gmail is connected.
              </EmptyState>
            ) : (
              <EmptyState icon="compass" title={view === 'new' ? 'Nothing new right now' : 'Nothing here'}>
                {view === 'new' && reviewedBelow > 0
                  ? `${reviewedBelow} posting${reviewedBelow === 1 ? '' : 's'} scored below ${minScore}. Lower the minimum score to see them.`
                  : view === 'new'
                    ? 'Press Check now, or import a job you found yourself.'
                    : view === 'closed'
                      ? "Jobs taken down from the company's own site land here, and so do ones you mark Closed."
                      : view === 'unverified'
                        ? 'Jobs no check has confirmed for 10 days land here. That happens when their site refuses the app. They return to New when a check finds them again.'
                        : ''}
              </EmptyState>
            )
          ) : (
            <>
              {page.items.length > 0 && <div className="list">{page.items.map(row)}</div>}
              <ShowMore list={matches} />
              {page.items.length > 0 && reviewedBelow > 0 && (
                <p className="muted small-text">
                  {reviewedBelow} more posting{reviewedBelow === 1 ? '' : 's'} scored below {minScore}. Lower the minimum score to see them.
                </p>
              )}
              {inWaiting > 0 && (
                <div className="card waiting">
                  <div className="row wrap">
                    <div className="grow">
                      <b>
                        {inWaiting} {aiReady ? 'not reviewed yet' : `below your minimum score of ${minScore}`}
                      </b>
                      <div className="muted small-text">
                        {aiReady
                          ? `The AI reviews ${aiPerRun} per check, best keyword matches first. Until then these are ranked by keywords only, which rarely reach ${minScore}.`
                          : 'Ranked by how many of their keywords your resume covers.'}
                      </div>
                    </div>
                    {aiReady && (
                      <button onClick={reviewNow} disabled={running}>
                        <Icon name="sparkle" size={14} /> Review 12 now
                      </button>
                    )}
                    <button className="ghost" onClick={() => setShowWaiting(!showWaiting)} aria-expanded={showWaiting}>
                      {showWaiting ? 'Hide them' : 'Show them'}
                    </button>
                  </div>
                  {showWaiting &&
                    (waiting.page === null ? (
                      <Skeleton rows={2} />
                    ) : (
                      <>
                        <div className="list" style={{ marginTop: 12 }}>{waiting.page.items.map(row)}</div>
                        <ShowMore list={waiting} />
                      </>
                    ))}
                </div>
              )}
            </>
          )}
        </>
      )}
      {importing && (
        <ImportModal
          onClose={() => setImporting(false)}
          onDone={(p) => {
            setImporting(false)
            toast.success(`Imported "${p.title}"${p.company ? ` at ${p.company}` : ''}`)
            // A job you had already may sit on another tab.
            setView(p.closed_at ? 'closed' : p.status === 'new' ? 'new' : p.status === 'saved' ? 'saved' : 'added')
            reload()
          }}
        />
      )}
    </div>
  )
}

/** The next page of a list, when there is one. */
function ShowMore({ list }: { list: JobPages }) {
  const left = list.page ? list.page.total - list.page.items.length : 0
  if (left <= 0) return null
  return (
    <button className="show-more" onClick={list.more} disabled={list.loadingMore}>
      {list.loadingMore && <Spinner />} Show {Math.min(PAGE, left)} more <span className="muted">({left} left)</span>
    </button>
  )
}
