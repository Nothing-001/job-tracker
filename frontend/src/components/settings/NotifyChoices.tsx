import type { NotifySettings } from '../../api'
import { timeZone } from '../../util'
import { Choice, Switch } from '../form'
import { SaveBar } from './SaveBar'
import { useSaved } from './useSaved'

const HOURS = Array.from({ length: 24 }, (_, h) => [h, `${String(h).padStart(2, '0')}:00`] as const)
const GHOST_DAYS = [0, 14, 21, 28, 42, 56, 90].map((d) => [d, d === 0 ? 'Never' : d % 7 === 0 ? `${d / 7} weeks` : `${d} days`] as const)

/** Which notifications to get, when the morning summary comes, and when to suggest "ghosted". */
export function NotifyChoices({ saved, send }: { saved: NotifySettings; send: (s: NotifySettings) => Promise<NotifySettings> }) {
  const keep = (changes: Partial<NotifySettings>) => send({ ...saved, ...changes, time_zone: saved.time_zone || timeZone() })
  const { values: s, field, tick, bar, onSubmit } = useSaved(saved, keep, () => {})
  return (
    <form onSubmit={onSubmit}>
      <Switch {...tick('matches')} hint="After each automatic check: the best three, each with its pay and score. None below where your Min pay slider starts.">New strong matches</Switch>
      <Switch {...tick('alerts')} hint="When Gmail, a backup, the AI or a job check stops working. At most once a day each.">Problems that need you</Switch>
      <Switch {...tick('alert_setup')} hint="Once a day, until every site is done.">Reminder to set up job alerts</Switch>
      <Switch {...tick('digest')} hint="The day's interviews, deadlines and follow-ups.">Morning summary</Switch>
      <div className="form-grid" style={{ margin: '14px 0' }}>
        <Choice label="Send the summary at" of={HOURS} {...field('digest_hour', Number)} disabled={!s.digest} hint={`In ${saved.time_zone || "the laptop's time zone"}.`} />
        <Choice label="Suggest “ghosted” when nobody replies for" of={GHOST_DAYS} {...field('ghost_after_days', Number)} />
      </div>
      <SaveBar {...bar} />
    </form>
  )
}
