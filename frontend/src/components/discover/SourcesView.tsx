import { api, noFeed } from '../../api'
import { useLoad } from '../../hooks'
import { kept } from '../../kept'
import { glides } from '../../motion'
import { plural } from '../../util'
import { Fold, Skeleton } from '../ui'
import { AlertEmails } from './AlertEmails'
import { CareersSites } from './CareersSites'
import { JobBoards } from './JobBoards'
import { LastCheck } from './LastCheck'
import { NotRead } from './NotRead'
import { Portals } from './Portals'
import { SourceRegistry } from './SourceRegistry'

const sources = kept('sources', api.jobSources)

/** How the last check went, what it couldn't read, and everything else about the sources a press away. */
export function SourcesView({ onManage }: { onManage: () => void }) {
  const { data } = useLoad(sources())
  if (!data) return <Skeleton rows={4} />
  const chosen = data.companies.filter((c) => c.selected)
  const auto = chosen.filter((c) => c.automatic && !noFeed(c))
  const portals = chosen.filter((c) => !c.automatic || noFeed(c))
  const inUse = data.boards.filter((b) => b.in_use).length + data.feeds.length
  const sending = data.alerts.filter((a) => a.emails > 0).length
  return (
    <div className="settings-grid" ref={glides}>
      <LastCheck last={data.last_run} onManage={onManage} />
      <NotRead companies={auto} custom={data.custom} />
      <Fold title="Company careers sites" note={`${auto.length + data.custom.length} sites, and how each did last time`}>
        <CareersSites auto={auto} data={data} />
      </Fold>
      <Fold title="Job boards and feeds" note={`${inUse} of ${data.boards.length + data.feeds.length} in use`}>
        <JobBoards data={data} />
      </Fold>
      <Fold title="Job-alert emails" note={`${sending} of ${data.alerts.length} sites have sent you one`}>
        <AlertEmails alerts={data.alerts} />
      </Fold>
      {portals.length > 0 && (
        <Fold title="Check these yourself" note={`${plural(portals.length, 'company', 'companies')} the app can't read`}>
          <Portals portals={portals} />
        </Fold>
      )}
      <Fold title="Every source" note="How each is read, what it costs, and why some aren't read">
        <SourceRegistry />
      </Fold>
    </div>
  )
}
