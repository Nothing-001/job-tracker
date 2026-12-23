import type { NotifySettings } from '../../api'
import { useAction, useForm } from '../../hooks'
import { timeZone } from '../../util'
import { Check, Options } from '../form'
import { Spinner } from '../ui'

const HOURS = Array.from({ length: 24 }, (_, h) => [h, `${String(h).padStart(2, '0')}:00`] as const)
const GHOST_DAYS = [0, 14, 21, 28, 42, 56, 90].map((d) => [d, d === 0 ? 'never' : d % 7 === 0 ? `${d / 7} weeks` : `${d} days`] as const)

// Which notifications to get, when the morning summary comes, and when to suggest "ghosted".
export function NotifyChoices({ value, onSave }: { value: NotifySettings; onSave: (s: NotifySettings) => Promise<void> }) {
  const { values: s, field, tick } = useForm(value) // a new `value` remounts this (key below), so no syncing effect is needed
  const { run, busy } = useAction()
  const zone = s.time_zone || timeZone()
  const changed = JSON.stringify(s) !== JSON.stringify(value) || (!value.time_zone && !!zone)
  return (
    <div className="notify-choices">
      <div className="row-title">What you're told</div>
      <Check {...tick('matches')}>New strong matches, after each automatic check (every 12 hours while the laptop runs Job Tracker)</Check>
      <Check {...tick('alerts')}>
        When something stops working: Gmail needs reconnecting, a backup fails, the AI or a job check fails (at most once a day each)
      </Check>
      <Check {...tick('alert_setup')}>
        A daily reminder to set up job alerts, until every site is done (run Set up job alerts.cmd on the laptop, in job-tracker\scripts)
      </Check>
      <div className="inline">
        <Check {...tick('digest')}>A morning summary of the day's interviews, deadlines and follow-ups, at</Check>
        <select aria-label="Summary time" {...field('digest_hour', Number)} disabled={!s.digest}>
          <Options of={HOURS} />
        </select>
      </div>
      <div className="inline">
        <span>Suggest marking an application ghosted after</span>
        <select aria-label="Ghosted after" {...field('ghost_after_days', Number)}>
          <Options of={GHOST_DAYS} />
        </select>
        <span>with no reply</span>
      </div>
      <div className="muted small-text">Times are in {zone || "this laptop's time zone"}.</div>
      {changed && (
        <div>
          <button className="primary small" onClick={() => run(() => onSave({ ...s, time_zone: zone }))} disabled={busy}>
            {busy && <Spinner />} Save
          </button>
        </div>
      )}
    </div>
  )
}
