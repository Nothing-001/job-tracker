import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { Posting, PostingQuery, RefreshStatus } from '../api'
import { CheckProgress } from '../components/discover/CheckProgress'
import { ImportModal } from '../components/discover/ImportModal'
import { NothingHere } from '../components/discover/NothingHere'
import { PostingRow } from '../components/discover/PostingRow'
import { RateJobs } from '../components/discover/RateJobs'
import { ShowMore } from '../components/discover/ShowMore'
import { SourcesView } from '../components/discover/SourcesView'
import type { From, View } from '../components/discover/types'
import { useJobPages } from '../components/discover/useJobPages'
import { WaitingGroup } from '../components/discover/WaitingGroup'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import { PageHeader, Skeleton, Spinner, Tabs } from '../components/ui'
import { useAction, useLoad, usePolling, useSettled } from '../hooks'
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

/** Where jobs come from, and whether the last check was over a day ago: Job Tracker wasn't running. */
const sourcesNow = async () => {
  const sources = await api.jobSources()
  const at = sources.last_run?.ran_at
  return { sources, stale: !!at && Date.now() - utcTime(at) > 24 * 3600_000 }
}

export default function Discover() {
  const toast = useToast()
  const nav = useNavigate()
  const [params] = useSearchParams()
  // An alert about the sources links straight to their tab (/discover?view=sources).
  const [view, setView] = useState<View>(() => VIEWS.find((v) => v.k === params.get('view'))?.k ?? 'new')
  const { data: loaded, reload: loadSources } = useLoad(sourcesNow)
  const sources = loaded?.sources ?? null
  const [minScore, setMinScore] = useState<number | null>(null)
  const [q, setQ] = useState('')
  const [from, setFrom] = useState<From>('all')
  const { run, isBusy } = useAction()
  const [check, setCheck] = useState<RefreshStatus | null>(null)
  const [importing, setImporting] = useState(false)
  const [sort, setSort] = useState<'match' | 'pay' | 'newest'>('match')
  const [aiReady, setAiReady] = useState(false)
  const [googleReady, setGoogleReady] = useState(false)
  const [aiPerRun, setAiPerRun] = useState(12)
  const [showWaiting, setShowWaiting] = useState(false)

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

  useEffect(() => {
    api
      .settings()
      .then((s) => {
        setMinScore((m) => m ?? s.preferences.min_score)
        setAiPerRun(s.preferences.ai_per_run)
        setGoogleReady(s.features.google_check)
      })
      .catch(() => setMinScore((m) => m ?? 0)) // list everything rather than nothing
    api.aiStatus().then((s) => setAiReady(s.available)).catch(() => {})
  }, [])

  // ---- a check or a review, which runs in the background on the server
  const { start: watch } = usePolling({
    ask: api.refreshStatus,
    every: 1500,
    settled: (st) => {
      setCheck(st)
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
      setCheck(null)
      toast.error(message)
    },
  })
  useEffect(() => {
    // one started elsewhere: on another device, or by the schedule
    api.refreshStatus().then((st) => st.state === 'running' && watch()).catch(() => {})
  }, [watch])

  const begin = (what: () => Promise<RefreshStatus>) =>
    run(async () => {
      setCheck(await what())
      watch()
    }, 'check')
  const refresh = () => begin(api.refreshJobs)
  const reviewNow = () => begin(() => api.reviewJobs(12))

  // ---- what you do to one job
  const act = async (p: Posting, status: 'saved' | 'dismissed' | 'new') => {
    leaves(p)
    if (!(await run(() => api.setPostingStatus(p.id, status), `move ${p.id}`))) reload()
  }

  // Closed jobs leave New, and Not closed takes one off the Closed list; anywhere else the row just updates.
  const markClosed = async (p: Posting, closed: boolean) => {
    const gone = (view === 'new' && closed) || (view === 'closed' && !closed)
    if (gone) leaves(p)
    const done = await run(async () => {
      const updated = await api.setPostingClosed(p.id, closed)
      if (!gone) changes(updated)
    }, `move ${p.id}`)
    if (!done) reload()
  }

  // a "Still open?" answer: the row shows the job as it stands now; one that turned out open leaves the Closed tab
  const checked = (updated: Posting) => {
    if (view === 'closed' && !updated.closed_at) {
      leaves(updated)
      toast.success('Still open, so it is back in your lists.')
    } else changes(updated)
  }

  const estimate = (p: Posting) => run(async () => changes(await api.estimatePay(p.id)), `pay ${p.id}`)

  const add = (p: Posting) =>
    run(async () => {
      const app = await api.addPosting(p.id)
      toast.success(`Added ${p.company || p.title} to your pipeline`)
      nav(`/applications/${app.id}`)
    }, `add ${p.id}`)

  const running = check?.state === 'running'
  const lastRan = sources?.last_run?.ran_at ?? null
  const page = matches.page
  const count = (k: From) => (page ? ` (${page.counts[k]})` : '')
  const inWaiting = view !== 'new' || !page ? 0 : aiReady ? page.waiting : page.waiting + page.reviewed_below
  const reviewedBelow = view === 'new' && page && aiReady ? page.reviewed_below : 0
  const row = (p: Posting) => (
    <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} googleReady={googleReady} estimating={isBusy(`pay ${p.id}`)}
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
      {loaded?.stale && !running && lastRan && (
        <div className="warn-box">
          Last checked {ago(lastRan)}. Job Tracker only looks for new openings while it's running, so press Check now to catch up.
        </div>
      )}
      {running && check && <CheckProgress check={check} />}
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
              <option value="all">All sources{count('all')}</option>
              <option value="company">Company careers sites{count('company')}</option>
              <option value="alerts">Job-alert emails{count('alerts')}</option>
              <option value="boards">Job boards &amp; feeds{count('boards')}</option>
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
            <NothingHere view={view} noSources={noSources} minScore={minScore} reviewedBelow={reviewedBelow} />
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
                <WaitingGroup count={inWaiting} list={waiting} row={row} aiReady={aiReady} aiPerRun={aiPerRun} minScore={minScore} running={running}
                  shown={showWaiting} onToggle={() => setShowWaiting(!showWaiting)} onReview={reviewNow} />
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
