import { useState } from 'react'
import type { Posting } from '../../api'
import { fmtDate, fmtUtc, openExternal, safeHref } from '../../util'
import { ExternalLink } from '../ExternalLink'
import Icon from '../Icon'
import { ScorePill } from '../ui'
import { PayInline } from './PayLabels'
import { PostingDetails } from './PostingDetails'
import { SEP } from './types'
import type { View } from './types'

interface RowProps {
  p: Posting
  view: View
  aiReady: boolean
  googleReady: boolean
  estimating: boolean
  onAct: (p: Posting, status: 'saved' | 'dismissed' | 'new') => void
  onClosed: (p: Posting, closed: boolean) => void
  onChecked: (updated: Posting) => void
  onEstimate: (p: Posting) => void
  onAdd: (p: Posting) => void
  onOpenApp: (applicationId: number) => void
}

/** One posting: a compact row (what, where, pay, the AI's one-line verdict) that opens to the full review. */
export function PostingRow({ p, view, aiReady, googleReady, estimating, onAct, onClosed, onChecked, onEstimate, onAdd, onOpenApp }: RowProps) {
  const [open, setOpen] = useState(false)
  const checkable = view !== 'dismissed' && p.status !== 'expired'
  const hasDetails = p.ai_reasons.length > 0 || p.ai_gaps.length > 0 || !!p.description || !!p.pay || aiReady || checkable
  return (
    <div className={`card item compact ${open ? 'open' : ''}`}>
      <ScorePill score={p.score} ai={p.ai_score !== null}
        title={p.ai_score === null && p.over_level ? 'Keyword match score. The AI skips jobs that ask for more experience than your level.' : undefined} />
      <div className="item-main">
        <div className="item-title">
          <span className="item-name">{p.title}</span>
          {p.source_link ? (
            <ExternalLink className="tag" href={p.source_link} title="Listing source">
              via {p.source_label}
            </ExternalLink>
          ) : (
            <span className="tag">{p.source_label}</span>
          )}
          {!p.closed_at && (p.unverified_days ?? 0) >= 4 && (
            <span className="tag exp-tag"
              title="No check has confirmed this job lately, usually because its site refuses the app. It may already be gone: open the link to be sure.">
              Not checked in {p.unverified_days} days
            </span>
          )}
          {p.outside_cities && (
            <span className="tag"
              title="You track all of India and this job is in another city, so its score is 10 points lower than the same job in one of your cities.">
              Outside your cities
            </span>
          )}
          {p.closed_at && (
            <span className="tag closed-tag"
              title={p.closed_by === 'you' ? `You marked it closed (${fmtUtc(p.closed_at)})`
                : `Taken down from the company's site: a check noticed on ${fmtUtc(p.closed_at)}`}>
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
                <ExternalLink href={p.twin_url}
                  title="The same job on the company's own careers site. Checks follow this one to see whether the job is still open.">
                  {`on ${p.company || 'the company'}'s site`.replace(/ /g, '\u00a0')}
                </ExternalLink>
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
          <PostingDetails p={p} aiReady={aiReady} googleReady={googleReady} checkable={checkable} estimating={estimating}
            onChecked={onChecked} onEstimate={onEstimate} />
        )}
        {hasDetails && (
          <button className="link small-text details-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? 'Hide details' : 'Details'}
          </button>
        )}
      </div>
      <div className="item-actions">
        {safeHref(p.url) && (
          <button className="ghost small" onClick={() => openExternal(p.url)}>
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
