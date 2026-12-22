import type { CatalogCompany } from '../../api'
import { ExternalLink } from '../ExternalLink'

/** Companies whose careers site can't be read: their own pages, to check or turn alerts on at. */
export function Portals({ portals }: { portals: CatalogCompany[] }) {
  return (
      <div className="card">
        <h2>Check these yourself ({portals.length})</h2>
        <p className="muted" style={{ marginTop: 0 }}>
          These companies' careers sites can't be read automatically: they run their own portals, or have no public job feed.
          Create a job alert on each: once Gmail is connected, the alert emails add their openings here.
        </p>
        <div className="portal-grid">
          {portals.map((c) => (
            <ExternalLink key={c.id} className="portal" href={c.portal}>
              <b>{c.name}</b>
              <span className="muted small-text">{c.hubs.join(', ')}</span>
              {c.note && <span className="small-text">{c.note}</span>}
            </ExternalLink>
          ))}
        </div>
      </div>
  )
}
