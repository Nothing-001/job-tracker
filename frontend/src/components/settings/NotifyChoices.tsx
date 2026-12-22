import { useState } from 'react'
import type { NotifySettings } from '../../api'
import { useAction } from '../../hooks'
import { Spinner } from '../ui'

const HOURS = Array.from({ length: 24 }, (_, h) => h)
const GHOST_DAYS = [0, 14, 21, 28, 42, 56, 90]
const browserZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || ''

// Which notifications to get, when the morning summary comes, and when to suggest "ghosted".
export function NotifyChoices({ value, onSave }: { value: NotifySettings; onSave: (s: NotifySettings) => Promise<void> }) {
  const [s, setS] = useState(value) // a new `value` remounts this (key below), so no syncing effect is needed
  const { run, busy } = useAction()
  const zone = s.time_zone || browserZone()
  const changed = JSON.stringify(s) !== JSON.stringify(value) || (!value.time_zone && !!zone)
  const set = (patch: Partial<NotifySettings>) => setS({ ...s, ...patch })
  const save = () => run(() => onSave({ ...s, time_zone: zone }))
  return (
    <div className="notify-choices">
      <div className="row-title">What you're told</div>
      <label className="check">
        <input type="checkbox" checked={s.matches} onChange={(e) => set({ matches: e.target.checked })} /> New strong
        matches, after each automatic check (every 12 hours while the laptop runs Job Tracker)
      </label>
      <label className="check">
        <input type="checkbox" checked={s.alerts} onChange={(e) => set({ alerts: e.target.checked })} /> When something
        stops working: Gmail needs reconnecting, a backup fails, the AI or a job check fails (at most once a day each)
      </label>
      <label className="check">
        <input type="checkbox" checked={s.alert_setup} onChange={(e) => set({ alert_setup: e.target.checked })} /> A daily
        reminder to set up job alerts, until every site is done (run Set up job alerts.cmd on the laptop)
      </label>
      <div className="inline">
        <label className="check">
          <input type="checkbox" checked={s.digest} onChange={(e) => set({ digest: e.target.checked })} /> A morning
          summary of the day's interviews, deadlines and follow-ups, at
        </label>
        <select aria-label="Summary time" value={s.digest_hour} onChange={(e) => set({ digest_hour: Number(e.target.value) })} disabled={!s.digest}>
          {HOURS.map((h) => (
            <option key={h} value={h}>
              {String(h).padStart(2, '0')}:00
            </option>
          ))}
        </select>
      </div>
      <div className="inline">
        <span>Suggest marking an application ghosted after</span>
        <select aria-label="Ghosted after" value={s.ghost_after_days} onChange={(e) => set({ ghost_after_days: Number(e.target.value) })}>
          {GHOST_DAYS.map((d) => (
            <option key={d} value={d}>
              {d === 0 ? 'never' : d % 7 === 0 ? `${d / 7} weeks` : `${d} days`}
            </option>
          ))}
        </select>
        <span>with no reply</span>
      </div>
      <div className="muted small-text">Times are in {zone || "this laptop's time zone"}.</div>
      {changed && (
        <div>
          <button className="primary small" onClick={save} disabled={busy}>
            {busy ? <Spinner /> : null} Save
          </button>
        </div>
      )}
    </div>
  )
}
