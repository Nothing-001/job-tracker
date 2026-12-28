import type { CatalogCompany } from '../../api'
import { ExternalLink } from '../ExternalLink'

/** Companies whose careers site can't be read: their own pages, to check or turn alerts on at. */
export function Portals({ portals }: { portals: CatalogCompany[] }) {
  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>
        The app can't read these companies' careers sites. Turn on the job alerts of the ones you like: with Gmail connected, the
        openings in them show up in Discover.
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
    </>
  )
}
