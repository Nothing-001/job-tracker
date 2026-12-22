import { api } from '../../api'
import type { CalendarInfo } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { LOCAL_HOSTS, onLaptop, openExternal } from '../../util'
import { CopyButton } from '../CopyButton'
import { useConfirm, useToast } from '../Feedback'
import Icon from '../Icon'
import { Spinner } from '../ui'

/** Your rounds and deadlines in a calendar app, through a secret link. */
export function CalendarFeed() {
  const toast = useToast()
  const confirm = useConfirm()
  const { data: info, setData: setInfo } = useLoad(api.calendar)
  const { run, busy } = useAction()

  const act = (f: () => Promise<CalendarInfo>, done?: string) =>
    run(async () => {
      setInfo(await f())
      if (done) toast.success(done)
    })
  const tz = () => Intl.DateTimeFormat().resolvedOptions().timeZone ?? ''
  const reset = async () => {
    const ok = await confirm({
      title: 'Make a new calendar link?',
      message: 'The current link stops working, so calendars subscribed to it stop updating. Add the new link to them instead.',
      confirmLabel: 'New link',
    })
    if (ok) act(() => api.calendarOn(tz()), 'New link made. Add it to your calendar again.')
  }
  const off = async () => {
    const ok = await confirm({
      title: 'Turn the calendar off?',
      message: 'The link stops working. Calendars that subscribed to it keep their last copy until you remove them there.',
      confirmLabel: 'Turn off',
      danger: true,
    })
    if (ok) act(() => api.calendarOff())
  }

  const base = onLaptop() ? (info?.public_origin ?? info?.private_origin ?? window.location.origin) : window.location.origin
  const url = info?.path ? base + info.path : ''
  // Other devices can open an https address that isn't this laptop's own; Google's servers only a public one.
  const reachable = url.startsWith('https://') && !LOCAL_HOSTS.includes(new URL(url).hostname)
  const forGoogle = reachable && !info?.private_origin
  const webcal = url.replace(/^https?:/, 'webcal:')

  return (
    <div className="card">
      <div className="section-head">
        <h2>Calendar</h2>
        {info?.enabled && <span className="tag st-ok">On</span>}
      </div>
      <p className="muted small-text" style={{ marginTop: 0 }}>
        Your interview rounds, deadlines and follow-ups in Google Calendar or your phone's calendar, kept up to date. Rounds
        come with a reminder an hour before.
      </p>
      {!info ? (
        <Spinner />
      ) : !info.enabled ? (
        <button className="primary small" onClick={() => act(() => api.calendarOn(tz()), 'Calendar link ready.')} disabled={busy}>
          <Icon name="calendar" size={14} /> Turn on
        </button>
      ) : (
        <>
          <div className="row wrap" style={{ gap: 8 }}>
            <input className="grow" readOnly value={url} onFocus={(e) => e.target.select()} aria-label="Calendar link" />
            <CopyButton text={url} label="Copy link" />
          </div>
          {!reachable && (
            <p className="hint-text">
              This link works only on this laptop. Turn on the public link (Public link (on or off).cmd), then open this page
              again, so Google Calendar and your phone can reach it.
            </p>
          )}
          {reachable && !forGoogle && (
            <p className="hint-text">
              Your link is private (Tailscale only), so Google Calendar's servers can't fetch it. iPhone / Mac works on a
              device signed in to your Tailscale; for Google Calendar, turn the public link on.
            </p>
          )}
          <div className="head-actions" style={{ marginTop: 10 }}>
            <button
              className="primary small"
              disabled={!forGoogle}
              onClick={() => openExternal(`https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcal)}`)}
            >
              <Icon name="plus" size={14} /> Add to Google Calendar
            </button>
            <button className="small" disabled={!reachable} onClick={() => (window.location.href = webcal)}>
              iPhone / Mac
            </button>
            <button className="ghost small" onClick={reset} disabled={busy}>
              New link
            </button>
            <button className="ghost small danger" onClick={off} disabled={busy}>
              Turn off
            </button>
          </div>
          <p className="hint-text" style={{ marginBottom: 0 }}>
            Google's phone app can't add a calendar by link, so press "Add to Google Calendar" on a computer (this laptop
            works): it then shows in Google Calendar on your phone too. Google fetches changes every few hours, and only while
            your laptop is on, so for a round in the next day also use the calendar button on the Upcoming page. Anyone with
            this link can see your schedule; "New link" retires it.
          </p>
        </>
      )}
    </div>
  )
}
