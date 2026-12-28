import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../api'
import type { OtherListing, Posting, PostingQuery, RefreshStatus } from '../api'
import { CheckProgress } from '../components/discover/CheckProgress'
import { ImportModal } from '../components/discover/ImportModal'
import { NothingHere } from '../components/discover/NothingHere'
import { PostingRow } from '../components/discover/PostingRow'
import { RateJobs } from '../components/discover/RateJobs'
import { ShowMore } from '../components/discover/ShowMore'
import { SourcesView } from '../components/discover/SourcesView'
import type { From, View } from '../components/discover/types'
import { movingOff, useJobPages } from '../components/discover/useJobPages'
import { WaitingGroup } from '../components/discover/WaitingGroup'
import { useToast } from '../components/Feedback'
import { Options } from '../components/form'
import Icon from '../components/Icon'
import { PageHeader, Skeleton, Spinner, Tabs } from '../components/ui'
import { useAction, useLoad, usePolling, useRest, useSettled } from '../hooks'
import { kept, useHere } from '../kept'
import { glides } from '../motion'
import { ago, fmtUtc, plural, utcTime } from '../util'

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

const FIRST = 12 // rows drawn with the page: more than a screen holds
const SORTS = [['match', 'Best match first'], ['pay', 'Highest pay first'], ['newest', 'Newest first']] as const
const FROM = [['all', 'All sources'], ['company', 'Company careers sites'], ['alerts', 'Job-alert emails'], ['boards', 'Job boards & feeds']] as const

/** The numbers at the top, and whether the last check was over a day ago: Job Tracker wasn't running. */
const topOfPage = kept('discover', async () => {
  const now = await api.discoverNumbers()
  return { ...now, stale: !!now.last_checked && Date.now() - utcTime(now.last_checked) > 24 * 3600_000 }
})

export default function Discover() {
  const toast = useToast()
  const nav = useNavigate()
  const [params] = useSearchParams()
  // An alert about the sources links straight to their tab (/discover?view=sources).
  const [view, setView] = useHere<View>('view', VIEWS.find((v) => v.k === params.get('view'))?.k ?? 'new')
  const { data: now, reload: loadTop } = useLoad(topOfPage())
  const aiReady = now?.ai ?? false
  const [chosenMin, setMinScore] = useHere<number | null>('min', null) // null: your own, from Settings
  const minScore = chosenMin ?? now?.min_score ?? null
  const [q, setQ] = useHere('q', '')
  const [from, setFrom] = useHere<From>('from', 'all')
  const { run } = useAction()
  const [check, setCheck] = useState<RefreshStatus | null>(null)
  const [checksSeen, setChecksSeen] = useState(0)
  const [importing, setImporting] = useState(false)
  const [sort, setSort] = useHere<PostingQuery['sort']>('sort', 'match')
  const [showWaiting, setShowWaiting] = useHere('waiting', false)
  const [filtering, setFiltering] = useState(false) // on a phone, where the filters wait behind a button

  // ---- what's listed. The server sorts, filters and counts, so it's over every job on the tab, not one page of them.
  const search = useSettled(q)
  const min = useSettled(chosenMin)
  const query: PostingQuery | null = view === 'sources' || view === 'rate' ? null
    : { status: view, q: search, origin: from === 'all' ? undefined : from, sort, min_score: view === 'new' ? (min ?? 'yours') : undefined }
  // With AI on, keyword scores rarely reach the minimum: postings the AI hasn't reviewed yet wait in their own
  // group instead of disappearing. Reviewed ones below the minimum stay behind the slider, and so do jobs asking for
  // more experience than your level when Settings shows them (the AI doesn't review those: their score is capped).
  const rest = useRest()
  const matches = useJobPages(query)
  const waiting = useJobPages(query && view === 'new' && showWaiting ? { ...query, group: aiReady ? 'waiting' : 'below' } : null)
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

  // ---- a check or a review, which runs in the background on the server
  const tell = (st: RefreshStatus) => {
    const r = st.state === 'done' ? st.result : null
    if (r && 'sources' in r) {
      toast.success(`Checked ${r.sources} sources · ${r.fetched} openings listed · ${r.added} new${r.ai_scored ? ` · ${r.ai_scored} AI-ranked` : ''}`)
      if (r.failed) toast.info(`${plural(r.failed, 'source')} couldn't be read. See the Sources tab.`)
    } else if (r) {
      toast.success(r.ai_scored ? `The AI reviewed ${plural(r.ai_scored, 'posting')}` : 'Nothing was waiting for a review')
    } else if (st.state === 'error') {
      toast.error(st.error ?? 'The check failed.')
    }
  }
  const watch = usePolling({
    ask: api.refreshStatus,
    every: 1500,
    settled: (st) => {
      setCheck(st)
      if (st.state === 'running') return false
      if (check) tell(st) // not one that ended before you came back: the answer kept from then still had it running
      reload()
      loadTop()
      setChecksSeen((n) => n + 1)
      return true
    },
    failed: (message) => {
      setCheck(null)
      toast.error(message)
    },
  })
  useEffect(() => {
    if (now?.checking) watch() // one started elsewhere: on another device, or by the schedule
  }, [now, watch])

  const begin = (what: () => Promise<RefreshStatus>) =>
    run(async () => {
      setCheck(await what())
      watch()
    }, 'check')

  // ---- what you do to one job
  const act = async (p: Posting, status: 'saved' | 'dismissed' | 'new') => {
    leaves(p)
    if (!(await movingOff(p, view, () => run(() => api.setPostingStatus(p.id, status), `move ${p.id}`)))) reload()
  }
  // One you mark as closed leaves New, and one you mark as open leaves Closed; anywhere else the row just updates.
  const markClosed = async (p: Posting, closed: boolean) => {
    const gone = (view === 'new' && closed) || (view === 'closed' && !closed)
    if (gone) leaves(p)
    const tell = () => run(async () => {
      const updated = await api.setPostingClosed(p.id, closed)
      if (!gone) changes(updated)
    }, `move ${p.id}`)
    if (!(await (gone ? movingOff(p, view, tell) : tell()))) reload()
  }

  // a "Still open?" answer: the row shows the job as it stands now; one that turned out open leaves the Closed tab
  const checked = (updated: Posting) => {
    if (view === 'closed' && !updated.closed_at) {
      leaves(updated)
      toast.success('Still open, so it is back in your lists.')
    } else changes(updated)
  }

  const setApart = (listing: OtherListing) =>
    run(async () => {
      await api.setApart(listing.id)
      toast.success(`"${listing.title}" is a job of its own now, on New.`)
      reload()
    }, `move ${listing.id}`)

  const add = (p: Posting) =>
    run(async () => {
      const app = await api.addPosting(p.id)
      toast.success(`Added ${p.company || p.title} to your pipeline`)
      nav(`/applications/${app.id}`)
    }, `add ${p.id}`)

  const filtersOn = [from !== 'all', sort !== 'match', view === 'new' && chosenMin !== null].filter(Boolean).length
  const running = check?.state === 'running'
  const lastRan = now?.last_checked ?? null
  const page = matches.page
  const inWaiting = view !== 'new' || !page ? 0 : aiReady ? page.waiting : page.waiting + page.reviewed_below
  const reviewedBelow = view === 'new' && page && aiReady ? page.reviewed_below : 0
  const leftOut = [
    page?.hidden.level && `${plural(page.hidden.level, 'job')} asking for 3 or more years of experience`,
    page?.hidden.internship && plural(page.hidden.internship, 'internship'),
  ].filter(Boolean).join(' and ')
  const row = (p: Posting) => (
    <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} googleReady={!!now?.google}
      onAct={act} onClosed={markClosed} onChecked={checked} onApart={setApart} onAdd={add} onOpenApp={(id) => nav(`/applications/${id}`)} />
  )

  return (
    <div className="wide" ref={glides}>
      <PageHeader
        title="Discover"
        subtitle={
          <>
            <span className="roomy">Openings from {now ? `${now.planned} sources` : 'your sources'}, matched to your resume. </span>
            {lastRan && <>Last checked {fmtUtc(lastRan)}.</>}
          </>
        }
        actions={
          <>
            <button onClick={() => setImporting(true)}>
              <Icon name="link" /> Import a job
            </button>
            <button className="primary" onClick={() => begin(api.refreshJobs)} disabled={running}>
              {running ? <Spinner /> : <Icon name="refresh" />} {running ? 'Checking…' : 'Check now'}
            </button>
          </>
        }
      />
      {now?.stale && !running && lastRan && (
        <div className="warn-box">
          Last checked {ago(lastRan)}. Job Tracker only looks for new openings while it's running, so press Check now to catch up.
        </div>
      )}
      {running && check && <CheckProgress check={check} />}
      <Tabs value={view} onChange={setView} tabs={VIEWS} />
      {view === 'rate' ? (
        <RateJobs />
      ) : view === 'sources' ? (
        <SourcesView key={checksSeen} onManage={() => nav('/settings?tab=companies')} />
      ) : (
        <>
          <div className={`toolbar folds ${filtering ? 'open' : ''}`}>
            <div className="input-icon">
              <Icon name="search" />
              <input placeholder="Search title, company, location" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            <button className="filters" onClick={() => setFiltering(!filtering)} aria-expanded={filtering}>
              Filters{filtersOn > 0 && ` (${filtersOn})`}
            </button>
            <select value={from} onChange={(e) => setFrom(e.target.value as From)} aria-label="Where from">
              <Options of={FROM.map(([k, name]) => [k, page ? `${name} (${page.counts[k]})` : name])} />
            </select>
            <select value={sort} onChange={(e) => setSort(e.target.value as typeof sort)} aria-label="Sort">
              <Options of={SORTS} />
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
            <NothingHere view={view} noSources={now?.planned === 0} minScore={minScore} reviewedBelow={reviewedBelow} />
          ) : (
            <>
              {page.items.length > 0 && <div className="list" ref={glides}>{(rest ? page.items : page.items.slice(0, FIRST)).map(row)}</div>}
              <ShowMore list={matches} />
              {page.items.length > 0 && reviewedBelow > 0 && (
                <p className="muted small-text">
                  {plural(reviewedBelow, 'more posting')} scored below {minScore}. Lower the minimum score to see them.
                </p>
              )}
              {inWaiting > 0 && (
                <WaitingGroup count={inWaiting} list={waiting} row={row} aiReady={aiReady} aiPerRun={now?.ai_per_run ?? 12} minScore={minScore}
                  running={running} shown={showWaiting} onToggle={() => setShowWaiting(!showWaiting)} onReview={() => begin(() => api.reviewJobs(12))} />
              )}
            </>
          )}
          {leftOut && (
            <p className="muted small-text">
              Not shown: {leftOut}. <Link to="/settings?tab=search">Change this in Settings</Link>
            </p>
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
