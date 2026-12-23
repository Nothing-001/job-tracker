import { api, noFeed } from '../../api'
import { useLoad } from '../../hooks'
import { Skeleton } from '../ui'
import { AlertEmails } from './AlertEmails'
import { CareersSites } from './CareersSites'
import { JobBoards } from './JobBoards'
import { LastCheck } from './LastCheck'
import { Portals } from './Portals'
import { SourceRegistry } from './SourceRegistry'

export function SourcesView({ onManage }: { onManage: () => void }) {
  const { data } = useLoad(api.jobSources)
  if (!data) return <Skeleton rows={4} />
  const chosen = data.companies.filter((c) => c.selected)
  const auto = chosen.filter((c) => c.automatic && !noFeed(c))
  const portals = chosen.filter((c) => !c.automatic || noFeed(c))
  return (
    <div className="settings-grid">
      <LastCheck last={data.last_run} onManage={onManage} />
      <CareersSites auto={auto} data={data} />
      <JobBoards data={data} />
      {portals.length > 0 && <Portals portals={portals} />}
      <SourceRegistry />
      <AlertEmails alerts={data.alerts} />
    </div>
  )
}
