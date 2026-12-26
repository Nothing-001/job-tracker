import type { ReactNode } from 'react'
import type { Posting } from '../../api'
import { glides } from '../../motion'
import Icon from '../Icon'
import { Skeleton } from '../ui'
import { ShowMore } from './ShowMore'
import type { JobPages } from './useJobPages'

interface Props {
  count: number
  list: JobPages
  row: (p: Posting) => ReactNode
  aiReady: boolean
  aiPerRun: number
  minScore: number | null
  /** a check or a review is under way */
  running: boolean
  shown: boolean
  onToggle: () => void
  onReview: () => void
}

/** Jobs below your minimum score that the AI hasn't reviewed yet: kept apart instead of disappearing. */
export function WaitingGroup({ count, list, row, aiReady, aiPerRun, minScore, running, shown, onToggle, onReview }: Props) {
  return (
    <div className="card waiting">
      <div className="row wrap">
        <div className="grow">
          <b>
            {count} {aiReady ? 'not reviewed yet' : `below your minimum score of ${minScore}`}
          </b>
          <div className="muted small-text">
            {aiReady
              ? `The AI reviews ${aiPerRun} per check: in turn, the best title and the best keyword match. Until then these are ranked by keywords only, which rarely reach ${minScore}.`
              : 'Ranked by how many of their keywords your resume covers.'}
          </div>
        </div>
        {aiReady && (
          <button onClick={onReview} disabled={running}>
            <Icon name="sparkle" size={14} /> Review 12 now
          </button>
        )}
        <button className="ghost" onClick={onToggle} aria-expanded={shown}>
          {shown ? 'Hide them' : 'Show them'}
        </button>
      </div>
      {shown &&
        (list.page === null ? (
          <Skeleton rows={2} />
        ) : (
          <>
            <div className="list" style={{ marginTop: 12 }} ref={glides}>{list.page.items.map(row)}</div>
            <ShowMore list={list} />
          </>
        ))}
    </div>
  )
}
