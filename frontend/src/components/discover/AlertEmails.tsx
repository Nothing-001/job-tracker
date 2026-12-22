import type { SourcesData } from '../../api'
import { ago } from '../../util'
import { ExternalLink } from '../ExternalLink'
import Icon from '../Icon'

/** Where to turn job-alert emails on, and which sites' have arrived. */
export function AlertEmails({ alerts }: { alerts: SourcesData['alerts'] }) {
  return (
    <div className="card">
      <h2>Job-alert emails</h2>
      <p className="muted" style={{ marginTop: 0 }}>
        Sites like LinkedIn and Naukri don't allow automated reading, but their alert emails do the same job. Turn alerts on for
        the roles and cities you want, and Gmail sync adds every job in them here.
      </p>
      <div className="chips">
        {alerts
          .filter((a) => a.setup_url)
          .map((a) => (
            <ExternalLink key={a.id} className="filter" href={a.setup_url}>
              {a.name} <Icon name="external" size={12} />
            </ExternalLink>
          ))}
      </div>
      <ul className="alert-status">
        {alerts
          .filter((a) => a.setup_url)
          .map((a) => (
            <li key={a.id}>
              <b>{a.name}</b>
              {a.emails > 0 ? (
                <span className="chip">
                  {a.jobs} {a.jobs === 1 ? 'job' : 'jobs'} from {a.emails} {a.emails === 1 ? 'email' : 'emails'}
                  {a.last_email ? `, last email ${ago(a.last_email)}` : ''}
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
