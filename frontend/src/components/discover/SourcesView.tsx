import { noFeed } from '../../api'
import type { SourcesData } from '../../api'
import { Skeleton } from '../ui'
import { AlertEmails } from './AlertEmails'
import { CareersSites } from './CareersSites'
import { JobBoards } from './JobBoards'
import { LastCheck } from './LastCheck'
import { Portals } from './Portals'
import { SourceRegistry } from './SourceRegistry'

export function SourcesView({ data, onManage }: { data: SourcesData | null; onManage: () => void }) {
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
