import type { SourcesData } from '../../api'
import { ago, plural } from '../../util'
import { ExternalLink } from '../ExternalLink'

type Alerts = SourcesData['alerts']

/** Where to turn each site's alert emails on. */
export function AlertLinks({ alerts }: { alerts: Alerts }) {
  return (
    <div className="chips">
      {alerts.map((a) => (
        <ExternalLink key={a.id} className="filter" href={a.setup_url} icon>{a.name}</ExternalLink>
      ))}
    </div>
  )
}

/** Which sites' alert emails have arrived; each name leads to where that site's are turned on. */
export function AlertEmails({ alerts }: { alerts: Alerts }) {
  return (
    <>
      <p className="muted" style={{ marginTop: 0 }}>
        These sites can't be read automatically, but their alert emails can. Turn alerts on there for your roles and cities, and the
        jobs in them show up in Discover.
      </p>
      <ul className="alert-status">
        {alerts.map((a) => (
          <li key={a.id}>
            <b><ExternalLink href={a.setup_url} icon>{a.name}</ExternalLink></b>
            {a.emails > 0 ? (
              <span className="chip">
                {plural(a.jobs, 'job')} from {plural(a.emails, 'email')}
                {a.last_email && `, last email ${ago(a.last_email)}`}
              </span>
            ) : (
              <span className="chip gap">none yet</span>
            )}
          </li>
        ))}
      </ul>
    </>
  )
}
