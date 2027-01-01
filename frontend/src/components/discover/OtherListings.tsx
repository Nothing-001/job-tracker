import type { OtherListing, Posting } from '../../api'
import { joined, SEP } from '../../util'
import { ExternalLink } from '../ExternalLink'
import { PayInline } from './PayLabels'

/** Where else a job is listed, on other sites or on its company's own. Its card stands for them all, and you can say that one of them is another job. */
export function OtherListings({ p, onApart }: { p: Posting; onApart: (listing: OtherListing) => void }) {
  if (p.also_listed.length === 0) return null
  return (
    <div>
      <span className="muted">The same job is also here:</span>
      {p.also_listed.map((x) => (
        <div key={x.id} className="pay-row">
          <span>
            <ExternalLink href={x.url}>{x.title}</ExternalLink>
            <span className="muted">
              {SEP}
              {joined([x.location, x.site])}
            </span>
            {x.pay && <> <PayInline pay={x.pay} /></>}
          </span>
          <button className="link small-text" onClick={() => onApart(x)} title="Gives it a place of its own on your list. Checks won't put the two together again.">
            Not the same job
          </button>
        </div>
      ))}
    </div>
  )
}
