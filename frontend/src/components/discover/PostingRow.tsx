import { useState } from 'react'
import type { OtherListing, Posting } from '../../api'
import { fmtDate, fmtUtc, openExternal, plural, safeHref, SEP, unprovenForm } from '../../util'
import { ExternalLink } from '../ExternalLink'
import Icon from '../Icon'
import { ScorePill } from '../ui'
import { PayInline } from './PayLabels'
import { PostingDetails } from './PostingDetails'
import type { View } from './types'

interface RowProps {
  p: Posting
  view: View
  aiReady: boolean
  googleReady: boolean
  onAct: (p: Posting, status: 'saved' | 'dismissed' | 'new') => void
  onClosed: (p: Posting, closed: boolean) => void
  onChecked: (updated: Posting) => void
  onApart: (listing: OtherListing) => void
  onAdd: (p: Posting) => void
  onOpenApp: (applicationId: number) => void
}

/** One posting: what, where, pay and why it fits, which opens to the AI's full review. The buttons stay where they are as it opens. */
export function PostingRow({ p, view, aiReady, googleReady, onAct, onClosed, onChecked, onApart, onAdd, onOpenApp }: RowProps) {
  const [open, setOpen] = useState(false)
  const checkable = view !== 'dismissed' && p.status !== 'expired'
  const hasDetails = [p.ai_reasons, p.ai_gaps, p.also_listed].some((x) => x.length > 0) || !!p.description || !!p.pay || aiReady || checkable
  return (
    <div className="card posting">
      <ScorePill score={p.score} ai={p.ai_score !== null}
        title={p.ai_score === null && p.not_for_you ? `Keyword match score. The AI skips this job. ${p.not_for_you}.` : undefined} />
      <div className="item-main">
        <div className="item-title">
          <span className="item-name">{p.title}</span>
          <ExternalLink className="tag" href={p.source_link} title={p.source_link ? 'Listing source' : undefined}>
            {p.source_link && 'via '}
            {p.source_label}
          </ExternalLink>
          {!p.closed_at && p.unverified_days >= 4 && (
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
          {p.said_gone && (
            <span className="tag closed-tag"
              title="Its own site answered that this job isn't there. It leaves your list once that's the answer again on another day.">
              Probably gone
            </span>
          )}
          {p.unproven_form && (
            <span className="tag exp-tag" title={unprovenForm(p.company)}>
              Unconfirmed form
            </span>
          )}
          {p.same_text && (
            <span className="tag exp-tag"
              title={`${p.listed_on} shows this same text for ${p.same_text} companies, with only the names changed. There may be no opening behind it, so it scores 35 at most and the AI skips it. Look on the company's own site.`}>
              Same text for {p.same_text} companies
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
            {p.listed_on && (
              <>
                {SEP}
                <ExternalLink href={p.twin_url ? p.url : null}
                  title={!p.twin_url ? 'This page only lists the job. Details looks for the company\'s own page where it may.'
                    : p.unproven_form ? 'Where it was found. Open goes to the form it led to.'
                      : "Where it was found. Open goes to the company's own page, which checks follow to see whether the job is still open."}>
                  {`${p.twin_url ? 'found' : 'listed'} on ${p.listed_on}`.replace(/ /g, '\u00a0')}
                </ExternalLink>
              </>
            )}
            {p.also_listed.length > 0 && (
              <>
                {SEP}
                <button className="link" onClick={() => setOpen(true)} title={`The same job on ${[...new Set(p.also_listed.map((x) => x.site))].join(', ')}`}>
                  {plural(p.also_listed.length, 'more listing').replace(/ /g, '\u00a0')}
                </button>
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
            {p.deadline && (
              <>
                {' '}
                <span className="tag exp-tag"
                  title={`Read from its text.${p.deadline.startsWith('apply') ? ' Add the job to your pipeline to be reminded of the day.' : ''}`}>
                  {p.deadline}
                </span>
              </>
            )}
            {p.graduates && (
              <>
                {' '}
                <span className="tag exp-tag" title="Read from its text. A job for other years than yours (Settings → Your details) stays below your minimum score.">
                  for {p.graduates}
                </span>
              </>
            )}
          </span>
        </div>
      </div>
      <div className="why">
        {p.ai_summary}{' '}
        {hasDetails && (
          <button className="link small-text" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? 'Hide details' : 'Details'}
          </button>
        )}
      </div>
      <div className="item-actions">
        {(safeHref(p.twin_url) || safeHref(p.url)) && (
          <button className="ghost small" onClick={() => openExternal(safeHref(p.twin_url) ?? p.url)}>
            <Icon name="external" size={14} /> Open
          </button>
        )}
        {p.status === 'added' && p.application_id ? (
          <button className="small" onClick={() => onOpenApp(p.application_id!)}>
            View in pipeline
          </button>
        ) : (
          <>
            {view === 'dismissed' ? (
              <button className="ghost small" onClick={() => onAct(p, 'new')}>
                Restore
              </button>
            ) : (
              <button className="ghost small" onClick={() => onAct(p, 'dismissed')} title="Not interested">
                <Icon name="x" size={14} /> Dismiss
              </button>
            )}
            {view === 'new' && (
              <button className="ghost small" onClick={() => onAct(p, 'saved')}>
                <Icon name="bookmark" size={14} /> Save
              </button>
            )}
            <button className={p.closed_at ? 'small' : 'primary small'} onClick={() => onAdd(p)}>
              <Icon name="plus" size={14} /> Add to pipeline
            </button>
          </>
        )}
      </div>
      {open && (
        <PostingDetails p={p} aiReady={aiReady} googleReady={googleReady} checkable={checkable} onChecked={onChecked} onApart={onApart}
          onClosed={p.status === 'added' ? undefined : onClosed} />
      )}
    </div>
  )
}
