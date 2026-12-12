import { useCallback, useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import type { CatalogCompany, Pay, Posting, RefreshStatus, SkipReason, SourcesData, StillOpen } from '../api'
import { useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import RateJobs from '../components/RateJobs'
import { EmptyState, PageHeader, ScorePill, Skeleton, Spinner, Tabs } from '../components/ui'
import { ago, annualInr, fmtDate, fmtDateTime, formatPay, safeHref } from '../util'

type View = 'new' | 'saved' | 'added' | 'dismissed' | 'closed' | 'sources' | 'rate'
type From = 'all' | 'company' | 'alerts' | 'boards'

const COMPANY = /^(greenhouse|lever|ashby|smartrecruiters|workable|workday|eightfold|oracle|jibe|amazon|radancy)(:|$)/
const ALERTS = /^(alert|email)(:|$)/
const fromOf = (source: string): From => (COMPANY.test(source) ? 'company' : ALERTS.test(source) ? 'alerts' : 'boards')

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
  const inFrom = (items ?? []).filter((p) => from === 'all' || fromOf(p.source) === from)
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
    (acc, p) => ({ ...acc, [fromOf(p.source)]: acc[fromOf(p.source)] + 1 }),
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
                      : ''}
              </EmptyState>
            )
          ) : (
            <>
              {shown.length > 0 && (
                <div className="list">
                  {shown.map((p) => (
                    <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} estimating={estimating === p.id}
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
                        <PostingRow key={p.id} p={p} view={view} aiReady={aiReady} estimating={estimating === p.id}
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

interface RowProps {
  p: Posting
  view: View
  aiReady: boolean
  estimating: boolean
  onAct: (p: Posting, status: 'saved' | 'dismissed' | 'new') => void
  onClosed: (p: Posting, closed: boolean) => void
  onChecked: (updated: Posting) => void
  onEstimate: (p: Posting) => void
  onAdd: (p: Posting) => void
  onOpenApp: (applicationId: number) => void
}

/** One posting: a compact row (what, where, pay, the AI's one-line verdict) that opens to the full review. */
// Between the parts of a detail line. The no-break space keeps each dot at the end of a line when the text
// wraps on a phone, never at the start of the next one.
const SEP = '\u00a0· '

/** What a "Still open?" answer says, in a sentence. */
function stillOpenText(r: StillOpen, p: Posting): string {
  const where = r.where ?? 'Its site'
  if (r.answer === 'open') return `Yes: ${where} still has it (checked just now).`
  if (r.answer === 'gone') {
    return `${where} says it's gone. Press Closed if you agree; otherwise checks close it once its site says so again on another day.`
  }
  if (r.answer === 'unclear') return `${where} didn't answer clearly (busy, or refusing the app). Try again later.`
  return p.source.startsWith('alert:') || p.source === 'email'
    ? "Alert sites like LinkedIn aren't read. Checks look for this job on the company's own site and follow it once found."
    : "Its site can't be asked about one job. Checks notice when it leaves the site's listing."
}

function PostingRow({ p, view, aiReady, estimating, onAct, onClosed, onChecked, onEstimate, onAdd, onOpenApp }: RowProps) {
  const [open, setOpen] = useState(false)
  const [asking, setAsking] = useState(false)
  const [answer, setAnswer] = useState<StillOpen | null>(null)
  const askStillOpen = async () => {
    setAsking(true)
    try {
      const r = await api.checkStillOpen(p.id)
      setAnswer(r)
      onChecked(r.posting)
    } catch (e) {
      setAnswer({ answer: 'unclear', where: null, posting: p })
      console.warn('Still open check failed', e)
    } finally {
      setAsking(false)
    }
  }
  const [fullText, setFullText] = useState(false)
  // Lists carry only the description's opening; the rest loads the first time you ask for it.
  const [whole, setWhole] = useState<string | null>(null)
  const [loadingText, setLoadingText] = useState(false)
  const checkable = view !== 'dismissed' && p.status !== 'expired'
  const hasDetails = p.ai_reasons.length > 0 || p.ai_gaps.length > 0 || !!p.description || !!p.pay || aiReady || checkable
  const toggleFullText = async () => {
    if (!fullText && p.description_full === false && whole === null) {
      setLoadingText(true)
      try {
        setWhole((await api.posting(p.id)).description)
      } catch {
        // keep the opening; the button stays so it can be tried again
      } finally {
        setLoadingText(false)
      }
    }
    setFullText(!fullText)
  }
  return (
    <div className={`card item compact ${open ? 'open' : ''}`}>
      <ScorePill score={p.score} ai={p.ai_score !== null}
        title={p.ai_score === null && p.over_level ? 'Keyword match score. The AI skips jobs that ask for more experience than your level.' : undefined} />
      <div className="item-main">
        <div className="item-title">
          <span className="item-name">{p.title}</span>
          {p.source_link ? (
            <a className="tag" href={p.source_link} target="_blank" rel="noreferrer noopener" title="Listing source">
              via {p.source_label}
            </a>
          ) : (
            <span className="tag">{p.source_label}</span>
          )}
          {p.closed_at && (
            <span className="tag closed-tag"
              title={p.closed_by === 'you' ? `You marked it closed (${fmtDateTime(p.closed_at + 'Z')})`
                : `Taken down from the company's site: a check noticed on ${fmtDateTime(p.closed_at + 'Z')}`}>
              Closed
            </span>
          )}
        </div>
        <div className="item-sub">
          <span className="sub-line">
            {p.company || 'Company not listed'}
            {SEP}
            {p.location || 'Location not stated'}
            {safeHref(p.twin_url) && (
              <>
                {SEP}
                <a href={safeHref(p.twin_url)} target="_blank" rel="noreferrer noopener"
                  title="The same job on the company's own careers site. Checks follow this one to see whether the job is still open.">
                  {`on ${p.company || 'the company'}'s site`.replace(/ /g, '\u00a0')}
                </a>
              </>
            )}
            {p.posted_at && `${SEP}${`posted ${fmtDate(p.posted_at)}`.replace(/ /g, '\u00a0')}`}
            {/* the pay and experience pills flow with the text, right after it */}
            {p.pay && <> <PayInline pay={p.pay} /></>}
            {p.experience_years !== null && p.experience_years >= 1 && (
              <>
                {' '}
                <span className="tag exp-tag" title="Years of experience the description asks for">
                  asks {p.experience_years}+ yrs
                </span>
              </>
            )}
          </span>
        </div>
        {p.ai_summary && !open && <div className="summary-line">{p.ai_summary}</div>}
        {open && (
          <div className="item-details">
            {p.ai_summary && <div className="item-body">{p.ai_summary}</div>}
            {(p.ai_reasons.length > 0 || p.ai_gaps.length > 0) && (
              <div className="chips">
                {p.ai_reasons.map((r) => (
                  <span key={r} className="chip">
                    {r}
                  </span>
                ))}
                {p.ai_gaps.map((g) => (
                  <span key={g} className="chip gap">
                    {g}
                  </span>
                ))}
              </div>
            )}
            <div className="pay-row">
              {p.pay ? (
                <PayBadge pay={p.pay} />
              ) : aiReady && p.status !== 'expired' ? (
                <button className="link small-text" onClick={() => onEstimate(p)} disabled={estimating}>
                  {estimating ? <Spinner /> : <Icon name="sparkle" size={13} />} Estimate pay
                </button>
              ) : (
                <span className="muted small-text">Pay not stated</span>
              )}
            </div>
            {checkable && (
              <div className="pay-row">
                <button className="link small-text" onClick={askStillOpen} disabled={asking}
                  title="Ask the job's own site right now whether it still has it">
                  {asking ? <Spinner /> : <Icon name="refresh" size={13} />} Still open?
                </button>
                {answer && (
                  <span className={`small-text ${answer.answer === 'open' ? 'ok-text' : answer.answer === 'gone' ? 'bad-text' : 'muted'}`}>
                    {stillOpenText(answer, p)}
                  </span>
                )}
              </div>
            )}
            {p.description && (
              <div className="item-body">
                <p className={fullText ? 'letter' : 'muted clamp'} style={{ margin: 0 }}>
                  {fullText ? (whole ?? p.description) : p.description}
                </p>
                <button className="link small-text" onClick={toggleFullText} disabled={loadingText}>
                  {loadingText ? <Spinner /> : fullText ? 'Show less' : 'Show full description'}
                </button>
              </div>
            )}
          </div>
        )}
        {hasDetails && (
          <button className="link small-text details-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? 'Hide details' : 'Details'}
          </button>
        )}
      </div>
      <div className="item-actions">
        {safeHref(p.url) && (
          <button className="ghost small" onClick={() => window.open(safeHref(p.url), '_blank', 'noopener,noreferrer')}>
            <Icon name="external" size={14} /> Open
          </button>
        )}
        {p.status === 'added' && p.application_id ? (
          <button className="small" onClick={() => onOpenApp(p.application_id!)}>
            View in pipeline
          </button>
        ) : (
          <>
            {view !== 'dismissed' && (p.closed_at ? (
              <button className="ghost small" onClick={() => onClosed(p, false)}
                title="It still takes applications: keep it, and checks won't close it again">
                Not closed
              </button>
            ) : (
              <button className="ghost small" onClick={() => onClosed(p, true)}
                title="It no longer takes applications. Unlike Dismiss, this doesn't tell the ranking you disliked it.">
                Closed
              </button>
            ))}
            {view !== 'dismissed' && (
              <button className="ghost small" onClick={() => onAct(p, 'dismissed')} title="Not interested">
                <Icon name="x" size={14} /> Dismiss
              </button>
            )}
            {view === 'new' && (
              <button className="ghost small" onClick={() => onAct(p, 'saved')}>
                <Icon name="bookmark" size={14} /> Save
              </button>
            )}
            {view === 'dismissed' && (
              <button className="ghost small" onClick={() => onAct(p, 'new')}>
                Restore
              </button>
            )}
            <button className="primary small" onClick={() => onAdd(p)}>
              <Icon name="plus" size={14} /> Add to pipeline
            </button>
          </>
        )}
      </div>
    </div>
  )
}

/** Pay in the row's one line: stated pay plainly, estimates with ≈ and whose estimate it is. */
function PayInline({ pay }: { pay: Pay }) {
  const stated = pay.source === 'posting'
  return (
    <span className={`pay-inline ${stated ? 'pay-stated' : 'pay-estimate'}`} title={pay.note || undefined}>
      {stated ? '' : '≈ '}
      {formatPay(pay)}
      {!stated && <span className="pay-meta"> {pay.source === 'adzuna' ? 'Adzuna' : 'AI'} est.</span>}
    </span>
  )
}

function SourceBadge({ ok, error, skipped }: { ok: boolean | null; error?: string | null; skipped?: SkipReason | null }) {
  if (skipped === 'robots') return <span className="tag" title={error ?? ''}>Opted out</span>
  if (skipped === 'no_feed') return <span className="tag" title={error ?? ''}>No public feed</span>
  if (ok === null || ok === undefined) return <span className="tag">Not checked yet</span>
  return ok ? <span className="tag st-ok">Working</span> : <span className="tag st-error" title={error ?? ''}>Failed</span>
}

/** The status cell: badge plus the reason, muted when the source was left out on purpose or read in part. */
function SourceState({ ok, error, skipped, note }: { ok: boolean | null; error: string | null; skipped: SkipReason | null; note?: string | null }) {
  return (
    <>
      <SourceBadge ok={ok} error={error} skipped={skipped} />
      {error && <div className={`${skipped ? 'muted' : 'fail-text'} small-text`}>{error}</div>}
      {note && <div className="muted small-text">{note}</div>}
    </>
  )
}

/** "22 somewhere else · 5 above your level": why openings a source listed weren't added. */
function droppedText(dropped: Record<string, number> | undefined, reasons: Record<string, string>): string {
  return Object.entries(dropped ?? {})
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([k, n]) => `${n} ${reasons[k] ?? k}`)
    .join(' · ')
}

const noFeed = (c: CatalogCompany) => c.sources.length > 0 && c.sources.every((s) => s.skipped === 'no_feed')

function SourcesView({ data, onManage }: { data: SourcesData | null; onManage: () => void }) {
  const [showAll, setShowAll] = useState(false)
  if (!data) return <Skeleton rows={4} />
  const chosen = data.companies.filter((c) => c.selected)
  const auto = chosen.filter((c) => c.automatic && !noFeed(c))
  // Companies to check yourself: their own portals, plus ones whose platform turned out to have no public feed.
  const portals = chosen.filter((c) => !c.automatic || noFeed(c))
  const failing = auto.filter((c) => c.sources.some((s) => s.ok === false && !s.skipped))
  const unreachable = failing.filter((c) => c.sources.some((s) => /couldn't connect|timed out/.test(s.error ?? ''))).length
  const rows = showAll ? auto : [...failing, ...auto.filter((c) => !failing.includes(c))].slice(0, 25)
  const last = data.last_run
  // "(20 open, 4 gone, 8 unclear)": what the job-by-job lookups answered, summed over platforms
  const answered = (a?: Record<string, { open?: number; gone?: number; unclear?: number }>) => {
    if (!a) return ''
    const sum = (k: 'open' | 'gone' | 'unclear') => Object.values(a).reduce((n, x) => n + (x[k] ?? 0), 0)
    const parts = [sum('open') && `${sum('open')} open`, sum('gone') && `${sum('gone')} gone`, sum('unclear') && `${sum('unclear')} unclear`]
    const text = parts.filter(Boolean).join(', ')
    return text ? ` (${text})` : ''
  }
  const heldBack = (c: { held?: string[]; suspect?: string[] }) => {
    const n = new Set([...(c.held ?? []), ...(c.suspect ?? [])]).size
    return n ? `${n} ${n === 1 ? 'site' : 'sites'} held back after a sudden change` : ''
  }
  return (
    <div className="settings-grid">
      <div className="card">
        <div className="section-head">
          <h2>Last check</h2>
          <button className="small" onClick={onManage}>
            <Icon name="settings" size={14} /> Choose sources
          </button>
        </div>
        {last ? (
          <div className="summary" style={{ marginBottom: 0 }}>
            <div className="card">
              <span className="label">Sources read</span>
              <span className="summary-v">{last.read ?? data.planned}</span>
              {last.read !== undefined && (
                <span className="muted small-text">
                  {[last.failed ? `${last.failed} failed${last.bot_checks ? ` (${last.bot_checks} at a bot check)` : ''}` : '', last.no_feed ? `${last.no_feed} to check yourself` : '', last.opted_out ? `${last.opted_out} opted out` : '']
                    .filter(Boolean)
                    .join(' · ') || 'all of them'}
                </span>
              )}
            </div>
            <div className="card">
              <span className="label">Openings listed</span>
              <span className="summary-v">{last.fetched}</span>
            </div>
            <div className="card">
              <span className="label">New matches added</span>
              <span className="summary-v">{last.added}</span>
            </div>
            {last.closing && (
              <div className="card">
                <span className="label">Taken down</span>
                <span className="summary-v">{last.closing.closed}</span>
                <span className="muted small-text">
                  {[
                    last.closing.reopened ? `${last.closing.reopened} listed again` : '',
                    last.closing.looked_up ? `${last.closing.looked_up} looked up${answered(last.closing.answers)}` : '',
                    last.closing.twins ? `${last.closing.twins} alert jobs matched to company sites` : '',
                    heldBack(last.closing),
                  ].filter(Boolean).join(' · ') || 'since the check before'}
                </span>
              </div>
            )}
            <div className="card">
              <span className="label">Took</span>
              <span className="summary-v">{Math.round(last.seconds)}s</span>
            </div>
          </div>
        ) : (
          <p className="muted">Nothing checked yet. Press Check now.</p>
        )}
      </div>

      <div className="card">
        <div className="section-head">
          <h2>Company careers sites ({auto.length})</h2>
          {auto.length > 25 && (
            <button className="link small-text" onClick={() => setShowAll(!showAll)}>
              {showAll ? 'Show fewer' : `Show all ${auto.length}`}
            </button>
          )}
        </div>
        {failing.length > 0 &&
          (unreachable >= failing.length / 2 ? (
            <div className="warn-box">
              {failing.length} couldn't be reached last time, which usually means the internet connection dropped or a firewall/VPN
              blocked them. They're retried on every check.
            </div>
          ) : (
            <div className="warn-box">
              {failing.length} couldn't be read last time. Companies sometimes move to a new careers site: open it, copy a job link, and
              add it under Settings → Job search → Other careers sites.
            </div>
          ))}
        <table className="table">
          <thead>
            <tr>
              <th>Company</th>
              <th>Platform</th>
              <th>Status</th>
              <th style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>Listed / new</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) =>
              c.sources.map((s, i) => (
                <tr key={s.token}>
                  <td>
                    {i === 0 && c.sources.length === 1 ? (
                      <b>{c.name}</b>
                    ) : (
                      <>
                        {i === 0 && <b>{c.name}</b>}
                        <div className="muted small-text">{s.board}</div>
                      </>
                    )}
                  </td>
                  <td>
                    {s.careers_url ? (
                      <a href={s.careers_url} target="_blank" rel="noreferrer noopener">
                        {s.platform}
                      </a>
                    ) : (
                      s.platform
                    )}
                  </td>
                  <td>
                    <SourceState ok={s.ok} error={s.error} skipped={s.skipped} note={s.note} />
                  </td>
                  <td style={{ textAlign: 'right' }} className="muted">
                    {s.fetched ?? '—'} / {s.kept ?? '—'}
                    {droppedText(s.dropped, data.drop_reasons) && (
                      <div className="small-text dropped" title="Openings listed but not added, and why">
                        left out: {droppedText(s.dropped, data.drop_reasons)}
                      </div>
                    )}
                  </td>
                </tr>
              )),
            )}
            {data.custom.map((s) => (
              <tr key={s.token}>
                <td>
                  <b>{s.label}</b> <span className="tag">yours</span>
                </td>
                <td>{s.careers_url ? <a href={s.careers_url} target="_blank" rel="noreferrer noopener">{s.platform}</a> : s.platform}</td>
                <td>
                  <SourceState ok={s.ok} error={s.error} skipped={s.skipped} note={s.note} />
                </td>
                <td style={{ textAlign: 'right' }} className="muted">
                  {s.fetched ?? '—'} / {s.kept ?? '—'}
                  {droppedText(s.dropped, data.drop_reasons) && (
                    <div className="small-text dropped">left out: {droppedText(s.dropped, data.drop_reasons)}</div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card">
        <h2>Job boards &amp; feeds</h2>
        {data.boards.map((b) => (
          <div className="setting-row" key={b.id}>
            <div>
              <div style={{ fontWeight: 600 }}>{b.name}</div>
              <div className="muted small-text">
                {!b.configured
                  ? b.setup
                  : !b.enabled
                    ? 'Turned off in Settings.'
                    : b.error ??
                      (b.fetched !== null
                        ? `${b.fetched} listed, ${b.kept} new last time${droppedText(b.dropped, data.drop_reasons) ? ` (left out: ${droppedText(b.dropped, data.drop_reasons)})` : ''}`
                        : 'Not checked yet')}
              </div>
            </div>
            {b.configured && b.enabled ? <SourceBadge ok={b.ok} error={b.error} /> : <span className="tag">{b.configured ? 'Off' : 'Needs a key'}</span>}
          </div>
        ))}
        {data.feeds.map((f) => (
          <div className="setting-row" key={f.url}>
            <div className="grow" style={{ overflowWrap: 'anywhere' }}>
              <div style={{ fontWeight: 600 }}>{f.url}</div>
              <div className="muted small-text">{f.error ?? (f.fetched !== null ? `${f.fetched} listed, ${f.kept} new last time` : 'Not checked yet')}</div>
            </div>
            <SourceBadge ok={f.ok} error={f.error} skipped={f.skipped} />
          </div>
        ))}
      </div>

      {portals.length > 0 && (
        <div className="card">
          <h2>Check these yourself ({portals.length})</h2>
          <p className="muted" style={{ marginTop: 0 }}>
            These companies' careers sites can't be read automatically: they run their own portals, or have no public job feed.
            Create a job alert on each: once Gmail is connected, the alert emails add their openings here.
          </p>
          <div className="portal-grid">
            {portals.map((c) => (
              <a key={c.id} className="portal" href={c.portal ?? '#'} target="_blank" rel="noreferrer noopener">
                <b>{c.name}</b>
                <span className="muted small-text">{c.hubs.join(', ')}</span>
                {c.note && <span className="small-text">{c.note}</span>}
              </a>
            ))}
          </div>
        </div>
      )}

      <div className="card">
        <h2>Job-alert emails</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          Sites like LinkedIn and Naukri don't allow automated reading, but their alert emails do the same job. Turn alerts on for
          the roles and cities you want, and Gmail sync adds every job in them here.
        </p>
        <div className="chips">
          {data.alerts
            .filter((a) => a.setup_url)
            .map((a) => (
              <a key={a.id} className="filter" href={a.setup_url ?? '#'} target="_blank" rel="noreferrer noopener">
                {a.name} <Icon name="external" size={12} />
              </a>
            ))}
        </div>
      </div>
    </div>
  )
}

function ImportModal({ onClose, onDone }: { onClose: () => void; onDone: (p: Posting) => void }) {
  const [url, setUrl] = useState('')
  const [text, setText] = useState('')
  const [company, setCompany] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      onDone(await api.importJob({ url: url || undefined, text: text || undefined, company: company || undefined }))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal title="Import a job" onClose={onClose}>
      <form className="form-grid" onSubmit={submit}>
        <label className="span2">
          Link to the posting
          <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://jobs.lever.co/…" />
          <span className="hint-text">Company careers pages work best. For LinkedIn or Naukri, paste the description below instead.</span>
        </label>
        <label className="span2">
          …or paste the job description
          <textarea rows={8} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <label>
          Company (optional)
          <input value={company} onChange={(e) => setCompany(e.target.value)} />
        </label>
        {error && <div className="error span2">{error}</div>}
        <div className="actions span2">
          <button type="button" className="ghost" onClick={onClose}>
            Cancel
          </button>
          <button className="primary" disabled={busy || (!url && text.trim().length < 100)}>
            {busy ? 'Reading…' : 'Import'}
          </button>
        </div>
      </form>
    </Modal>
  )
}

/** The range, then where it came from: stated pay looks settled; estimates say whose, how sure, and on what basis. */
function PayBadge({ pay }: { pay: Pay }) {
  const stated = pay.source === 'posting'
  const basis = pay.source === 'ai' ? pay.note.replace(/^AI estimate:\s*/, '') : ''
  return (
    <>
      <span className={`pay ${stated ? 'pay-stated' : 'pay-estimate'}`} title={pay.note || undefined}>
        <b>
          {stated ? '' : '≈ '}
          {formatPay(pay)}
        </b>
        <span className="pay-meta">
          {stated ? 'from the posting' : `${pay.source === 'adzuna' ? 'Adzuna' : 'AI'} estimate · ${pay.confidence} confidence`}
        </span>
      </span>
      {basis && (
        <span className="muted small-text pay-basis" title={basis}>
          {basis}
        </span>
      )}
    </>
  )
}
