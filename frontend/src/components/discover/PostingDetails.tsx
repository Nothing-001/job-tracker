import { useEffect, useEffectEvent, useState } from 'react'
import { api } from '../../api'
import type { GoogleCheck, Posting, StillOpen } from '../../api'
import { useAction } from '../../hooks'
import { SEP } from '../../util'
import { ExternalLink } from '../ExternalLink'
import Icon from '../Icon'
import { Spinner } from '../ui'
import { payBasis } from './PayLabels'

/** What a "Still open?" answer says, in a sentence. */
function stillOpenText(r: StillOpen, p: Posting): string {
  const where = r.where ?? 'Its site'
  if (r.answer === 'open') return `Yes: ${where} still has it (checked just now).`
  if (r.answer === 'gone') {
    return `${where} says it's gone. Press Mark as closed if you agree; otherwise checks close it once its site says so again on another day.`
  }
  if (r.answer === 'unclear') return `${where} didn't answer clearly (busy, or refusing the app). Try again later.`
  return p.source.startsWith('alert:') || p.source === 'email'
    ? "Alert sites like LinkedIn aren't read. Checks look for this job on the company's own site and follow it once found."
    : "Its site can't be asked about one job. Checks notice when it leaves the site's listing."
}

interface Props {
  p: Posting
  aiReady: boolean
  googleReady: boolean
  /** Its site can be asked whether the job is still up. */
  checkable: boolean
  estimating: boolean
  /** The job as it stands after its site was asked something. */
  onChecked: (updated: Posting) => void
  onEstimate: (p: Posting) => void
  /** Closes it, or opens it again; not for one that's in your pipeline. */
  onClosed?: (p: Posting, closed: boolean) => void
}

/** What opens under a posting: the AI's reasons and gaps, what its pay rests on, ways to ask whether it's still up, and its text. */
export function PostingDetails({ p, aiReady, googleReady, checkable, estimating, onChecked, onEstimate, onClosed }: Props) {
  const basis = p.pay ? payBasis(p.pay) : 'Pay not stated'
  return (
    <div className="item-details">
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
      {!p.pay && aiReady && p.status !== 'expired' ? (
        <div className="pay-row">
          <button className="link small-text" onClick={() => onEstimate(p)} disabled={estimating}>
            {estimating ? <Spinner /> : <Icon name="sparkle" size={13} />} Estimate pay
          </button>
        </div>
      ) : (
        basis && <div className="muted small-text">{basis}</div>
      )}
      {checkable && <Asks p={p} googleReady={googleReady} onChecked={onChecked} onClosed={onClosed} />}
      {p.description ? <Description p={p} /> : !p.closed_at && <Reading p={p} onRead={onChecked} />}
    </div>
  )
}

/** "Still open?" asks the job's own site; "Check on Google" searches Google for Jobs. Both only when you press them. You may know better. */
function Asks({ p, googleReady, onChecked, onClosed }: Pick<Props, 'p' | 'googleReady' | 'onChecked' | 'onClosed'>) {
  const still = useAction('inline')
  const [answer, setAnswer] = useState<StillOpen | null>(null)
  const askStillOpen = () => {
    setAnswer(null)
    still.run(async () => {
      const r = await api.checkStillOpen(p.id)
      setAnswer(r)
      onChecked(r.posting)
    })
  }
  const google = useAction('inline')
  const [listing, setListing] = useState<GoogleCheck | null>(null)
  const askGoogle = () => {
    setListing(null)
    google.run(async () => setListing(await api.googleCheck(p.id)))
  }
  return (
    <>
      <div className="pay-row">
        <button className="link small-text" onClick={askStillOpen} disabled={still.busy}
          title="Ask the job's own site right now whether it still has it">
          {still.busy ? <Spinner /> : <Icon name="refresh" size={13} />} Still open?
        </button>
        {answer && (
          <span className={`small-text ${answer.answer === 'open' ? 'ok-text' : answer.answer === 'gone' ? 'fail-text' : 'muted'}`}>
            {stillOpenText(answer, p)}
          </span>
        )}
        {still.error && <span className="small-text muted">{still.error}</span>}
        {googleReady && (
          <button className="link small-text" onClick={askGoogle} disabled={google.busy}
            title="Search Google for Jobs for this job (uses one JSearch search)">
            {google.busy ? <Spinner /> : <Icon name="search" size={13} />} Check on Google
          </button>
        )}
        {onClosed && (
          <button className="link small-text" onClick={() => onClosed(p, !p.closed_at)}
            title={p.closed_at ? "It still takes applications: keep it, and checks won't close it again"
              : "It no longer takes applications. Unlike Dismiss, this doesn't tell the ranking you disliked it."}>
            <Icon name={p.closed_at ? 'refresh' : 'x'} size={13} /> {p.closed_at ? 'Mark as open' : 'Mark as closed'}
          </button>
        )}
      </div>
      {google.error && <div className="small-text muted" style={{ marginBottom: 6 }}>{google.error}</div>}
      {listing && (
        <div className="small-text" style={{ marginBottom: 6 }}>
          {listing.answer === 'listed' ? (
            <>
              <span className="ok-text">Listed on Google for Jobs:</span>{' '}
              {listing.hits.map((h, i) => (
                <span key={i}>
                  {i > 0 && SEP}
                  <ExternalLink href={h.link}>{h.publisher ?? (h.link && 'link')}{h.direct && ' (employer)'}</ExternalLink>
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
    </>
  )
}

/** Many sites list jobs without describing them, and a check reads only so many descriptions. This one is read now. */
function Reading({ p, onRead }: { p: Posting; onRead: Props['onChecked'] }) {
  const { run, error } = useAction('inline')
  const read = useEffectEvent(() => void run(async () => onRead(await api.readDescription(p.id))))
  useEffect(() => read(), [])
  return (
    <div className="item-body muted">
      {error ?? (
        <>
          <Spinner /> Reading the description from {p.company ? `${p.company}'s` : 'its'} site…
        </>
      )}
    </div>
  )
}

function Description({ p }: { p: Posting }) {
  const [fullText, setFullText] = useState(false)
  // Lists carry only the description's opening; the rest loads the first time you ask for it.
  const [whole, setWhole] = useState<string | null>(null)
  const text = useAction()
  const toggleFullText = async () => {
    const missing = !fullText && !p.description_full && whole === null
    if (!missing || (await text.run(async () => setWhole((await api.posting(p.id)).description)))) setFullText(!fullText)
  }
  return (
    <div className="item-body">
      <p className={fullText ? 'letter' : 'muted clamp'} style={{ margin: 0 }}>
        {fullText ? (whole ?? p.description) : p.description}
      </p>
      <button className="link small-text" onClick={toggleFullText} disabled={text.busy}>
        {text.busy ? <Spinner /> : fullText ? 'Show less' : 'Show full description'}
      </button>
    </div>
  )
}
