// Discover → Rate: rate jobs Good / Maybe / No (keys 1, 2, 3; S to skip), see how well each way of ranking matches
// your ratings, and choose how jobs without an AI review are ranked. See backend/app/services/ranking.py.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api'
import type { Posting, Ranker, RankingInfo } from '../api'
import { safeHref } from '../util'
import { useToast } from './Feedback'
import Icon from './Icon'
import { ScorePill, Spinner } from './ui'
import { ExternalLink } from './ExternalLink'

const RANKERS: { k: Ranker; label: string; help: string }[] = [
  { k: 'keywords', label: 'Keywords', help: 'How much of each posting’s vocabulary your resume covers, plus role, city and level.' },
  { k: 'meaning', label: 'Keywords + meaning', help: 'Adds how close each posting’s meaning is to your resume, from a small model on your laptop.' },
  { k: 'learned', label: 'Learned from you', help: 'A model trained on your ratings and on what you save and dismiss.' },
]
const RATINGS = [
  { v: 2, label: 'Good', key: '1' },
  { v: 1, label: 'Maybe', key: '2' },
  { v: 0, label: 'No', key: '3' },
]
const pct = (x: number | null | undefined) => (x === null || x === undefined ? '—' : `${Math.round(x * 100)}%`)
const num = (x: number | null | undefined) => (x === null || x === undefined ? '—' : x.toFixed(2))

export default function RateJobs() {
  const toast = useToast()
  const [info, setInfo] = useState<RankingInfo | null>(null)
  const [job, setJob] = useState<Posting | null | undefined>(undefined)
  const [busy, setBusy] = useState<string | null>(null)
  const [more, setMore] = useState(false)
  const skipped = useRef<number[]>([])
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const refresh = useCallback(() => api.ranking().then(setInfo).catch((e) => toast.error(e.message)), [toast])
  const next = useCallback(
    () =>
      api
        .nextToRate(skipped.current)
        .then((j) => {
          setMore(false)
          setJob(j)
        })
        .catch((e) => toast.error(e.message)),
    [toast],
  )

  useEffect(() => {
    refresh()
    next()
  }, [refresh, next])

  // While the model downloads or providers are compared, check back every few seconds.
  useEffect(() => {
    if (!info || !(info.meaning.busy || info.meaning.state === 'downloading' || info.compare?.state === 'running')) return
    timer.current = setTimeout(refresh, 4000)
    return () => {
      if (timer.current) clearTimeout(timer.current)
    }
  }, [info, refresh])

  const rate = useCallback(
    async (v: number | null) => {
      if (!job || busy) return
      setBusy('rate')
      try {
        if (v === null) skipped.current.push(job.id)
        else await api.ratePosting(job.id, v)
        await Promise.all([next(), v === null ? null : refresh()])
      } catch (e) {
        toast.error((e as Error).message)
      } finally {
        setBusy(null)
      }
    },
    [job, busy, next, refresh, toast],
  )

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement || e.target instanceof HTMLSelectElement) return
      const r = RATINGS.find((x) => x.key === e.key)
      if (r) rate(r.v)
      else if (e.key.toLowerCase() === 's') rate(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [rate])

  const act = async (name: string, f: () => Promise<RankingInfo>, done?: string) => {
    setBusy(name)
    try {
      setInfo(await f())
      if (done) toast.success(done)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(null)
    }
  }

  const rated = info ? info.labels.good + info.labels.maybe + info.labels.no : 0
  const desc = job?.description ?? ''
  return (
    <div className="rating-view">
      <div className="card">
        <div className="section-head">
          <h2>Rate jobs</h2>
          <span className="muted small-text">
            {rated} rated{info ? ` · ${info.labels.good} good, ${info.labels.maybe} maybe, ${info.labels.no} no` : ''}
          </span>
        </div>
        <p className="muted small-text" style={{ marginTop: 0 }}>
          Would you apply? Your ratings measure how well each ranking below works for you, and teach the learned one.
          Jobs come from high, middle and low scores in turn, so the measure covers the whole range. Keys: 1 Good, 2
          Maybe, 3 No, S skip.
        </p>
        {job === undefined ? (
          <Spinner />
        ) : job === null ? (
          <p className="muted">You've rated every job there is. New ones arrive with the next check.</p>
        ) : (
          <div className="rate-job">
            <div className="rate-head">
              <ScorePill score={job.score} ai={job.ai_score !== null} />
              <div className="grow">
                <div className="row-title">{job.title}</div>
                <div className="muted small-text">
                  {job.company}
                  {job.location ? ` · ${job.location}` : ''}
                  {job.experience_years ? ` · ${job.experience_years}+ years` : ''}
                </div>
              </div>
              {safeHref(job.url) && (
                <ExternalLink className="small-text" href={job.url}>
                  Open <Icon name="external" size={12} />
                </ExternalLink>
              )}
            </div>
            {job.ai_summary && <p className="small-text">{job.ai_summary}</p>}
            <p className="rate-desc small-text">
              {more || desc.length <= 600 ? desc : desc.slice(0, 600) + '…'}
              {desc.length > 600 && (
                <button className="ghost small" onClick={() => setMore(!more)}>
                  {more ? 'Less' : 'More'}
                </button>
              )}
            </p>
            <div className="head-actions">
              {RATINGS.map((r) => (
                <button key={r.v} className={r.v === 2 ? 'primary' : ''} onClick={() => rate(r.v)} disabled={!!busy}>
                  {r.label} <kbd>{r.key}</kbd>
                </button>
              ))}
              <button className="ghost" onClick={() => rate(null)} disabled={!!busy}>
                Skip <kbd>S</kbd>
              </button>
            </div>
          </div>
        )}
      </div>

      {info && (
        <div className="card">
          <h2>How each ranking does on your ratings</h2>
          {info.evaluation.metrics.length === 0 ? (
            <p className="muted small-text">{info.evaluation.note}</p>
          ) : (
            <>
              <div className="table-wrap">
                <table className="metrics">
                  <thead>
                    <tr>
                      <th>Ranking</th>
                      <th title="Of the 10 highest-scored jobs you rated, the share you rated Good">Top 10 good</th>
                      <th title="The top 10's order, Good worth more than Maybe, 1 = perfect">NDCG@10</th>
                      <th title="The chance a Good job scores above a No job; 0.5 is a coin toss">AUC</th>
                      <th>Rated</th>
                    </tr>
                  </thead>
                  <tbody>
                    {info.evaluation.metrics.map((m) => (
                      <tr key={m.name}>
                        <td>{m.label}</td>
                        <td>{pct(m.precision_at_10)}</td>
                        <td>{num(m.ndcg_at_10)}</td>
                        <td>{num(m.auc)}</td>
                        <td>{m.n}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="muted small-text">
                Picking 10 of your rated jobs at random would find {pct(info.evaluation.random_precision)} good. Higher is
                better in every column; with few ratings the numbers move a lot.
              </p>
            </>
          )}

          <h3>Rank jobs without an AI review by</h3>
          {RANKERS.map((r) => {
            const blocked =
              r.k === 'learned' ? (info.learned_ready ? null : info.learned_note) : r.k === 'meaning' && info.meaning.state !== 'ready' ? info.meaning.detail : null
            return (
              <label className="check ranker" key={r.k}>
                <input
                  type="radio"
                  name="ranker"
                  checked={info.ranker === r.k}
                  disabled={!!busy || (!!blocked && info.ranker !== r.k)}
                  onChange={() => act('ranker', () => api.chooseRanker(r.k), `Jobs are now ranked by ${r.label.toLowerCase()}.`)}
                />
                <span>
                  <b>{r.label}</b> <span className="muted small-text">{blocked ?? r.help}</span>
                </span>
              </label>
            )
          })}
          {(info.meaning.state === 'missing' || info.meaning.state === 'error') && (
            <button className="small" onClick={() => act('meaning', api.prepareMeaning)} disabled={!!busy}>
              <Icon name="download" size={14} /> Get the meaning model (about 30 MB, once)
            </button>
          )}
          {(info.meaning.busy || info.meaning.state === 'downloading') && (
            <p className="muted small-text">
              <Spinner /> Preparing meaning scores…
            </p>
          )}
          <p className="muted small-text">
            The chosen ranking orders Discover, decides which jobs the AI reviews first, and gives the score of jobs the AI
            hasn't reviewed (strong matches and notifications use it too).
          </p>

          <h3>Do the AI providers agree?</h3>
          <p className="muted small-text">
            Scores 6 of your rated jobs with each AI provider (Claude Code and the free backups), to see how far apart
            they land and how each matches your ratings. Uses some AI; the free backups can take a few minutes.
          </p>
          <button className="small" onClick={() => act('compare', api.compareProviders)} disabled={!!busy || info.compare?.state === 'running' || rated < 3}>
            {info.compare?.state === 'running' ? <Spinner /> : <Icon name="sparkle" size={14} />} Compare providers
          </button>
          {info.compare?.state === 'error' && <p className="error-text small-text">{info.compare.detail}</p>}
          {info.providers && info.providers.providers.length > 0 && (
            <div className="table-wrap">
              <table className="metrics">
                <thead>
                  <tr>
                    <th>Provider</th>
                    <th title="Of the half of these jobs it scored highest, the share you rated Good">Top half good</th>
                    <th>AUC</th>
                    <th title="Average distance from the first provider's score, in points">Gap</th>
                    <th title="Rank correlation with the first provider (1 = same order)">Agreement</th>
                    <th>Time</th>
                  </tr>
                </thead>
                <tbody>
                  {info.providers.providers.map((p) => (
                    <tr key={p.name}>
                      <td>{p.label}</td>
                      {p.error ? (
                        <td colSpan={5} className="error-text">
                          {p.error}
                        </td>
                      ) : (
                        <>
                          <td>{pct(p.precision)}</td>
                          <td>{num(p.auc)}</td>
                          <td>{p.mean_gap ?? '—'}</td>
                          <td>{num(p.rank_agreement)}</td>
                          <td>{p.seconds ? `${p.seconds}s` : '—'}</td>
                        </>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
