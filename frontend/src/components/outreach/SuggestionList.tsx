import { Link } from 'react-router-dom'
import { label } from '../../api'
import type { Suggestion } from '../../api'
import Icon from '../Icon'
import { glides } from '../../motion'
import { EmptyState, Skeleton } from '../ui'
import type { ComposeSeed } from './ComposeModal'

/** Applications worth writing about today, each with one button that starts the email. */
export function SuggestionList({ suggestions, onCompose }: { suggestions: Suggestion[] | null; onCompose: (seed: ComposeSeed) => void }) {
  if (suggestions === null) return <Skeleton />
  if (suggestions.length === 0)
    return (
      <EmptyState icon="send" title="No follow-ups due">
        Suggestions appear when an application has been quiet for 10+ days, or right after an interview.
      </EmptyState>
    )
  return (
    <div className="list" ref={glides}>
      {suggestions.map((s) => (
        <div key={`${s.kind}-${s.application_id}`} className="card item">
          <div className="item-main">
            <div className="item-title">
              <span className={`tag k-${s.kind}`}>{label(s.kind)}</span>
              <Link to={`/applications/${s.application_id}`}>
                {s.company} — {s.role}
              </Link>
            </div>
            <div className="item-sub">
              {s.reason}
              {s.contact_name ? ` Contact: ${s.contact_name}.` : ' No contact saved for this company yet.'}
            </div>
          </div>
          <div className="item-actions">
            <button className="primary small" onClick={() => onCompose({ kind: s.kind, application_id: s.application_id, contact_id: s.contact_id })}>
              <Icon name="sparkle" size={14} /> Draft {label(s.kind).toLowerCase()}
            </button>
          </div>
        </div>
      ))}
    </div>
  )
}
