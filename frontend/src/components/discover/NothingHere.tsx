import { useNavigate } from 'react-router-dom'
import { plural } from '../../util'
import { EmptyState } from '../ui'
import type { View } from './types'

interface Props {
  view: View
  /** No company, careers link or job board is chosen in Settings. */
  noSources: boolean
  minScore: number | null
  /** jobs below the minimum score for good */
  reviewedBelow: number
  /** what the minimum pay leaves out (paysLessText) */
  paysLess: string
}

const WHY: Partial<Record<View, string>> = {
  closed: "Jobs taken down from the company's own site land here, and so do ones you mark Closed.",
  unverified: 'Jobs no check has confirmed for 10 days land here. That happens when their site refuses the app. They return to New when a check finds them again.',
}

/** What an empty tab says: why, and what to do about it. */
export function NothingHere({ view, noSources, minScore, reviewedBelow, paysLess }: Props) {
  const nav = useNavigate()
  if (view !== 'new') return <EmptyState icon="compass" title="Nothing here">{WHY[view] ?? ''}</EmptyState>
  if (noSources)
    return (
      <EmptyState icon="compass" title="Choose where to look" action={<button className="primary" onClick={() => nav('/settings?tab=companies')}>Choose companies</button>}>
        Pick companies, careers sites and job boards in Settings. Job-alert emails from LinkedIn, Naukri, Internshala and
        others also land here once Gmail is connected.
      </EmptyState>
    )
  const scoredLess = reviewedBelow > 0 && `${plural(reviewedBelow, 'posting')} scored below ${minScore}. Lower the minimum score to see them.`
  return (
    <EmptyState icon="compass" title={paysLess ? 'Nothing that pays this much' : 'Nothing new right now'}>
      {paysLess || scoredLess || 'Press Check now, or import a job you found yourself.'}
    </EmptyState>
  )
}
