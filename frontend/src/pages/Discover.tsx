import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import type { Posting, RefreshStatus, SourcesData } from '../api'
import { ImportModal } from '../components/discover/ImportModal'
import { PostingRow } from '../components/discover/PostingRow'
import { SourcesView } from '../components/discover/SourcesView'
import type { From, View } from '../components/discover/types'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import RateJobs from '../components/RateJobs'
import { EmptyState, PageHeader, Skeleton, Spinner, Tabs } from '../components/ui'
import { ago, annualInr, fmtDateTime } from '../util'

export default function Discover() {
  const toast = useToast()
  const nav = useNavigate()
  const [view, setView] = useState<View>('new')
  const [items, setItems] = useState<Posting[] | null>(null)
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
  const poll = useRef<ReturnType<typeof setTimeout> | null>(null)

  const load = useCallback(() => {
    if (view === 'sources' || view === 'rate') return
    api.postings(view, q).then(setItems).catch((e) => toast.error(e.message))
  }, [view, q, toast])
  const [stale, setStale] = useState(false)  // last check over a day ago: the app wasn't running
  const loadSources = useCallback(() => {
    api
      .jobSources()
      .then((s) => {
        setSources(s)
        const ran = s.last_run?.ran_at
        setStale(!!ran && Date.now() - new Date(ran + 'Z').getTime() > 24 * 3600_000)
      })
      .catch((e) => toast.error(e.message))
  }, [toast])

  useEffect(() => {
    const t = setTimeout(load, 200)
    return () => clearTimeout(t)
  }, [load])
  useEffect(() => {
    loadSources()
    api
      .settings()
      .then((s) => {
        setMinScore((m) => m ?? s.preferences.min_score)
        setAiPerRun(s.preferences.ai_per_run)
        setGoogleReady(s.features.jsearch)
      })
      .catch(() => {})
    api.aiStatus().then((s) => setAiReady(s.available)).catch(() => {})
  }, [loadSources])

  // A check runs in the background on the server; poll its progress (also picks up one started elsewhere).
  const watch = useCallback(() => {
    const tick = async () => {
      try {
        const st = await api.refreshStatus()
        setRun(st)
        if (st.state === 'running') {
          poll.current = setTimeout(tick, 1500)
          return
        }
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
        load()
        loadSources()
      } catch (e) {
        toast.error((e as Error).message)
      }
    }
    tick()
  }, [load, loadSources, toast])

  useEffect(() => {
    api.refreshStatus().then((st) => st.state === 'running' && watch()).catch(() => {})
    return () => {
      if (poll.current) clearTimeout(poll.current)
    }
  }, [watch])

  const refresh = async () => {
    try {
      setRun(await api.refreshJobs())
      watch()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const reviewNow = async () => {
    try {
      setRun(await api.reviewJobs(12))
      watch()
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  const act = async (p: Posting, status: 'saved' | 'dismissed' | 'new') => {
    setItems((xs) => xs?.filter((x) => x.id !== p.id) ?? null)
    try {
      await api.setPostingStatus(p.id, status)
    } catch (e) {
      toast.error((e as Error).message)
      load()
    }
  }

  // Closed jobs leave New, and Not closed takes one off the Closed list; anywhere else the row just updates.
  const markClosed = async (p: Posting, closed: boolean) => {
    const leaves = (view === 'new' && closed) || (view === 'closed' && !closed)
    if (leaves) setItems((xs) => xs?.filter((x) => x.id !== p.id) ?? null)
    try {
      const updated = await api.setPostingClosed(p.id, closed)
      if (!leaves) setItems((xs) => xs?.map((x) => (x.id === updated.id ? updated : x)) ?? null)
    } catch (e) {
      toast.error((e as Error).message)
      load()
    }
  }

  // a "Still open?" answer: the row shows the job as it stands now; one that turned out open leaves the Closed tab
  const checked = (updated: Posting) => {
    const leaves = view === 'closed' && !updated.closed_at
    setItems((xs) => (leaves ? xs?.filter((x) => x.id !== updated.id) : xs?.map((x) => (x.id === updated.id ? updated : x))) ?? null)
    if (leaves) toast.success('Still open, so it is back in your lists.')
  }

  const estimate = async (p: Posting) => {
    setEstimating(p.id)
    try {
      const updated = await api.estimatePay(p.id)
      setItems((xs) => xs?.map((x) => (x.id === p.id ? updated : x)) ?? null)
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
  const order = (a: Posting, b: Posting) =>
    sort === 'pay'
      ? annualInr(b.pay) - annualInr(a.pay)
      : sort === 'newest'
        ? (b.posted_at ?? b.fetched_at).localeCompare(a.posted_at ?? a.fetched_at)
        : 0
  const inFrom = (items ?? []).filter((p) => from === 'all' || p.origin === from)
  const min = minScore ?? 0
  const shown = inFrom.filter((p) => view !== 'new' || p.score >= min).sort(order)
  const below = view === 'new' ? inFrom.filter((p) => p.score < min) : []
  // With AI on, keyword scores rarely reach the minimum: postings the AI hasn't reviewed yet wait in their own
  // group instead of disappearing. Reviewed ones below the minimum stay behind the slider, and so do jobs asking for
  // more experience than your level, which the AI doesn't review (their score would be capped below it anyway).
  const waiting = aiReady ? below.filter((p) => p.ai_score === null && !p.over_level) : below
  const reviewedBelow = aiReady ? below.length - waiting.length : 0
  const lastRan = sources?.last_run?.ran_at ? sources.last_run.ran_at + 'Z' : null
  const counts = (items ?? []).reduce<Record<From, number>>(
    (acc, p) => ({ ...acc, [p.origin]: acc[p.origin] + 1 }),
    { all: items?.length ?? 0, company: 0, alerts: 0, boards: 0 },
  )
  const noSources = sources !== null && sources.planned === 0

  return (
    <div className="wide">
      <PageHeader
        title="Discover"
        subtitle={
          <>
            Openings from {sources ? `${sources.planned} sources` : 'your sources'}, matched to your resume.
            {sources?.last_run?.ran_at && <> Last checked {fmtDateTime(sources.last_run.ran_at + 'Z')}.</>}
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
      <Tabs
        value={view}
        onChange={setView}
        tabs={[
          { k: 'new', label: 'New' },
          { k: 'saved', label: 'Saved' },
          { k: 'added', label: 'In pipeline' },
          { k: 'dismissed', label: 'Dismissed' },
          { k: 'closed', label: 'Closed' },
          { k: 'unverified', label: 'Unverified' },
          { k: 'sources', label: 'Sources' },
          { k: 'rate', label: 'Rate' },
        ]}
      />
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
          {items === null ? (
            <Skeleton rows={4} />
          ) : shown.length === 0 && waiting.length === 0 ? (
            view === 'new' && noSources ? (
              <EmptyState icon="compass" title="Choose where to look" action={<button className="primary" onClick={() => nav('/settings?tab=search')}>Set up job search</button>}>
                Pick companies, careers sites and job boards in Settings. Job-alert emails from LinkedIn, Naukri, Internshala and
                others also land here once Gmail is connected.
              </EmptyState>
            ) : (
              <EmptyState icon="compass" title={view === 'new' ? 'Nothing new right now' : 'Nothing here'}>
                {view === 'new' && reviewedBelow > 0
                  ? `${reviewedBelow} posting${reviewedBelow === 1 ? '' : 's'} scored below ${min}. Lower the minimum score to see them.`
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
              {shown.length > 0 && (
                <div className="list">
                  {shown.map((p) => (
                    <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} googleReady={googleReady} estimating={estimating === p.id}
                      onAct={act} onClosed={markClosed} onChecked={checked} onEstimate={estimate} onAdd={add} onOpenApp={(id) => nav(`/applications/${id}`)} />
                  ))}
                </div>
              )}
              {shown.length > 0 && reviewedBelow > 0 && (
                <p className="muted small-text">
                  {reviewedBelow} more posting{reviewedBelow === 1 ? '' : 's'} scored below {min}. Lower the minimum score to see them.
                </p>
              )}
              {waiting.length > 0 && (
                <div className="card waiting">
                  <div className="row wrap">
                    <div className="grow">
                      <b>
                        {waiting.length} {aiReady ? 'not reviewed yet' : `below your minimum score of ${min}`}
                      </b>
                      <div className="muted small-text">
                        {aiReady
                          ? `The AI reviews ${aiPerRun} per check, best keyword matches first. Until then these are ranked by keywords only, which rarely reach ${min}.`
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
                  {showWaiting && (
                    <div className="list" style={{ marginTop: 12 }}>
                      {[...waiting].sort((a, b) => order(a, b) || b.score - a.score).map((p) => (
                        <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} googleReady={googleReady} estimating={estimating === p.id}
                          onAct={act} onClosed={markClosed} onChecked={checked} onEstimate={estimate} onAdd={add} onOpenApp={(id) => nav(`/applications/${id}`)} />
                      ))}
                    </div>
                  )}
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
            setView('new')
            load()
          }}
        />
      )}
    </div>
  )
}
