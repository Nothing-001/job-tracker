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

/** Where to turn job-alert emails on, and which sites' have arrived. */
export function AlertEmails({ alerts }: { alerts: Alerts }) {
  return (
    <div className="card">
      <h2>Job-alert emails</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Sites like LinkedIn and Naukri don't allow automated reading, but their alert emails do the same job. Turn alerts on for
        the roles and cities you want, and Gmail sync adds every job in them here.
      </p>
      <AlertLinks alerts={alerts} />
      <ul className="alert-status">
        {alerts.map((a) => (
          <li key={a.id}>
            <b>{a.name}</b>
            {a.emails > 0 ? (
              <span className="chip">
                {plural(a.jobs, 'job')} from {plural(a.emails, 'email')}
                {a.last_email && `, last email ${ago(a.last_email)}`}
              </span>
            ) : (
              <span className="chip gap">No alert email yet: switch an alert on</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
