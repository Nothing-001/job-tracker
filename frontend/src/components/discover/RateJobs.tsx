// Discover → Rate: rate jobs Good / Maybe / No (keys 1, 2, 3; S to skip), see how well each way of ranking matches
// your ratings, and choose how jobs without an AI review are ranked. See backend/app/services/ranking.py.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import type { Posting, RankingInfo } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { safeHref } from '../../util'
import { ExternalLink } from '../ExternalLink'
import { useToast } from '../Feedback'
import Icon from '../Icon'
import { ScorePill, Spinner } from '../ui'
import { RankingCard } from './RankingCard'

const RATINGS = [
  { v: 2, label: 'Good', key: '1' },
  { v: 1, label: 'Maybe', key: '2' },
  { v: 0, label: 'No', key: '3' },
]
export function RateJobs() {
  const toast = useToast()
  const { data: info, setData: setInfo, reload: refresh } = useLoad(api.ranking)
  const [job, setJob] = useState<Posting | null | undefined>(undefined)
  const { run, busy } = useAction()
  const [more, setMore] = useState(false)
  const skipped = useRef<number[]>([])
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const next = useCallback(async () => {
    const j = await api.nextToRate(skipped.current)
    setMore(false)
    setJob(j)
  }, [])
  useEffect(() => void run(next), [run, next])

  // While the model downloads or providers are compared, check back every few seconds.
  useEffect(() => {
    if (!info || !(info.meaning.busy || info.meaning.state === 'downloading' || info.compare?.state === 'running')) return
    timer.current = setTimeout(refresh, 4000)
    return () => {
      if (timer.current) clearTimeout(timer.current)
    }
  }, [info, refresh])

  const rate = useCallback(
    (v: number | null) =>
      job &&
      run(async () => {
        if (v === null) skipped.current.push(job.id)
        else {
          await api.ratePosting(job.id, v)
          refresh()
        }
        await next()
      }),
    [job, run, next, refresh],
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

  const act = (f: () => Promise<RankingInfo>, done?: string) =>
    run(async () => {
      setInfo(await f())
      if (done) toast.success(done)
    })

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
                <button key={r.v} className={r.v === 2 ? 'primary' : ''} onClick={() => rate(r.v)} disabled={busy}>
                  {r.label} <kbd>{r.key}</kbd>
                </button>
              ))}
              <button className="ghost" onClick={() => rate(null)} disabled={busy}>
                Skip <kbd>S</kbd>
              </button>
            </div>
          </div>
        )}
      </div>

      {info && <RankingCard info={info} rated={rated} busy={busy} act={act} />}
    </div>
  )
}
