import { api } from '../../api'
import type { Ranker, RankingInfo } from '../../api'
import Icon from '../Icon'
import { Spinner } from '../ui'

const RANKERS: { k: Ranker; label: string; help: string }[] = [
  { k: 'keywords', label: 'Keywords', help: 'How much of each posting’s vocabulary your resume covers, plus role, city and level.' },
  { k: 'meaning', label: 'Keywords + meaning', help: 'Adds how close each posting’s meaning is to your resume, from a small model on your laptop.' },
  { k: 'learned', label: 'Learned from you', help: 'A model trained on your ratings and on what you save and dismiss.' },
]
const pct = (x: number | null | undefined) => (x === null || x === undefined ? '—' : `${Math.round(x * 100)}%`)
const num = (x: number | null | undefined) => (x === null || x === undefined ? '—' : x.toFixed(2))

interface Props {
  info: RankingInfo
  rated: number
  busy: boolean
  /** Do something that answers with the ranking as it is afterwards. */
  act: (f: () => Promise<RankingInfo>, done?: string) => void
}

/** How each way of ranking does on your ratings, choosing one, and comparing the AI providers. */
export function RankingCard({ info, rated, busy, act }: Props) {
  return (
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
              disabled={busy || (!!blocked && info.ranker !== r.k)}
              onChange={() => act(() => api.chooseRanker(r.k), `Jobs are now ranked by ${r.label.toLowerCase()}.`)}
            />
            <span>
              <b>{r.label}</b> <span className="muted small-text">{blocked ?? r.help}</span>
            </span>
          </label>
        )
      })}
      {(info.meaning.state === 'missing' || info.meaning.state === 'error') && (
        <button className="small" onClick={() => act(api.prepareMeaning)} disabled={busy}>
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
      <button className="small" onClick={() => act(api.compareProviders)} disabled={busy || info.compare?.state === 'running' || rated < 3}>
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
  )
}
