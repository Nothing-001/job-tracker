import { Link } from 'react-router-dom'
import { plural, siteOf } from '../../util'
import { ExternalLink } from '../ExternalLink'
import Icon from '../Icon'
import { Spinner } from '../ui'
import { OpenQuestions } from './OpenQuestions'
import type { FillState, useFormFilling } from './useFormFilling'

interface Props {
  fill: FillState
  company: string
  onClose: () => void
  /** The form it asks about is the company's: it may be filled in. */
  onTheirs: () => void
  /** An answer of the AI's that you've read goes into the form, and it's asked again for what it couldn't answer. */
  onApprove: ReturnType<typeof useFormFilling>['approve']
  onAskAgain: ReturnType<typeof useFormFilling>['askAgain']
  onSubmitted?: () => void
  /** Keeps the company's own posting as the application's link, in place of the page that only listed the job. */
  onOwnLink?: (url: string) => void
}

/** How the form-filling browser is doing: on its way to the form, waiting for you, or what it has filled in and left for you. */
export function FillCard({ fill, company, onClose, onTheirs, onApprove, onAskAgain, onSubmitted, onOwnLink }: Props) {
  const { now } = fill
  const ended = now?.state === 'ended'
  const open = now?.ai_rule ? [] : (now?.open ?? []) // these have a place of their own, below the rest
  const needs = now?.needs_input.filter((n) => !open.some((q) => q.question === n.replace(/^[ *]+|[ *]+$/g, ''))) ?? []
  return (
    <div className="card autofill-card" role="status">
      <div className="section-head">
        <h2>
          <Icon name="bolt" size={16} /> Application form
        </h2>
        <button className="icon-btn" onClick={onClose} aria-label="Close">
          <Icon name="x" size={14} />
        </button>
      </div>
      {!now?.filled && !ended && <p style={{ marginTop: 0 }}>{fill.message}</p>}
      {fill.warnings.map((w) => (
        <div key={w} className="warn-box">
          {w}
        </div>
      ))}
      {fill.lost ? (
        <div className="error">The browser window didn't open. Press Fill application again.</div>
      ) : (
        (!now || now.state === 'looking') && <Spinner label="Finding the way to the form…" />
      )}
      {now && (
        <div className="facts">
          {now.error && <div className="error">{now.error}</div>}
          {now.state === 'waiting' && now.note && (
            <div className="warn-box" style={{ margin: 0 }}>
              <b>Your turn:</b> {now.note} <ExternalLink href={now.open_url} icon>{now.open_url && `Open ${siteOf(now.open_url)}`}</ExternalLink>
              {now.asks && (
                <div style={{ marginTop: 8 }}>
                  <button className="small" onClick={onTheirs}>
                    It's theirs, fill it in
                  </button>
                </div>
              )}
            </div>
          )}
          {now.filled > 0 && (
            <div className="info-box">
              Filled {plural(now.filled, 'field')}{ended ? '.' : ' so far. While the window is open, it fills each new step as it appears.'} Review
              everything, then press Next and Submit yourself.
            </div>
          )}
          {ended && !now.filled && !now.error && <div className="muted">The window is closed. The application wasn't filled in.</div>}
          {now.written.length > 0 && (
            <div className="open-questions">
              <div>
                <b>Written by the AI</b>, from your resume and your facts, and in the form already (outlined in blue). Read it there before you submit:
              </div>
              {now.written.map((w) => (
                <div key={w.question} className="open-question">
                  <b>{w.question}</b>
                  <div className="letter">{w.answer}</div>
                  <span className="muted small-text">From your resume or facts: “{w.quote}”</span>
                </div>
              ))}
            </div>
          )}
          {needs.length > 0 && (
            <div>
              <b>Needs you</b> (outlined in orange):
              <ul className="plain">
                {needs.map((n) => (
                  <li key={n}>{n}</li>
                ))}
              </ul>
              <span className="muted small-text">
                Fill these in on the form. To have it done next time, save it in <Link to="/settings?tab=profile">Your details</Link>, or in{' '}
                <Link to="/settings?tab=answers">Saved answers</Link> in the words the form asks it.
              </span>
            </div>
          )}
          {now.ai_rule && (
            <div className="warn-box" style={{ margin: 0 }}>
              <b>{company} has a rule about AI:</b> “{now.ai_rule}” So Job Tracker puts in no answers by the AI, no cover letter and no resume
              that it tailored. If an AI helped with your resume, that counts, too.
              {now.by_ai.length > 0 && <> <b>From before it said so, this is in:</b> {now.by_ai.join(', ')}. Put your own there.</>}
            </div>
          )}
          {open.length > 0 && <OpenQuestions questions={open} now={now} ended={ended} onApprove={onApprove} onAskAgain={onAskAgain} />}
          {now.left_alone.length > 0 && (
            <div className="muted small-text">
              <Icon name="shield" size={13} /> Left for you on purpose: {now.left_alone.join(', ')}
            </div>
          )}
          {now.posting_url && onOwnLink && (
            <div className="small-text">
              {company}'s own posting is on {siteOf(now.posting_url)}.{' '}
              <button className="link small-text" onClick={() => onOwnLink(now.posting_url!)}>
                Use it as this application's link
              </button>
            </div>
          )}
          {onSubmitted && (now.filled > 0 || ended) && (
            <div className="actions" style={{ justifyContent: 'flex-start' }}>
              <button className="primary small" onClick={onSubmitted}>
                I submitted it: mark as Applied
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
