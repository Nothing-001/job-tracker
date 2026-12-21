import { useState } from 'react'
import { api } from '../../api'
import type { GoogleCheck, Pay, Posting, StillOpen } from '../../api'
import { fmtDate, fmtDateTime, formatPay, openExternal, safeHref } from '../../util'
import Icon from '../Icon'
import { ScorePill, Spinner } from '../ui'
import type { View } from './types'
import { ExternalLink } from '../ExternalLink'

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

/** One posting: a compact row (what, where, pay, the AI's one-line verdict) that opens to the full review. */
export function PostingRow({ p, view, aiReady, googleReady, estimating, onAct, onClosed, onChecked, onEstimate, onAdd, onOpenApp }: RowProps) {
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
  const [googling, setGoogling] = useState(false)
  const [google, setGoogle] = useState<GoogleCheck | string | null>(null)
  const askGoogle = async () => {
    setGoogling(true)
    try {
      setGoogle(await api.googleCheck(p.id))
    } catch (e) {
      setGoogle(e instanceof Error ? e.message : 'Google for Jobs could not be asked.')
    } finally {
      setGoogling(false)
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
                {googleReady && (
                  <button className="link small-text" onClick={askGoogle} disabled={googling}
                    title="Search Google for Jobs for this job (uses one JSearch search)">
                    {googling ? <Spinner /> : <Icon name="search" size={13} />} Check on Google
                  </button>
                )}
              </div>
            )}
            {google && (
              <div className="small-text" style={{ marginBottom: 6 }}>
                {typeof google === 'string' ? (
                  <span className="muted">{google}</span>
                ) : google.answer === 'listed' ? (
                  <>
                    <span className="ok-text">Listed on Google for Jobs:</span>{' '}
                    {google.hits.map((h, i) => (
                      <span key={i}>
                        {i > 0 && SEP}
                        {h.link ? (
                          <ExternalLink href={h.link}>{h.publisher ?? 'link'}{h.direct ? ' (employer)' : ''}</ExternalLink>
                        ) : (
                          h.publisher
                        )}
                      </span>
                    ))}
                  </>
                ) : (
                  <span className="muted">
                    Not found on Google for Jobs. That can mean it's gone, or only that Google doesn't list it; nothing was closed.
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
