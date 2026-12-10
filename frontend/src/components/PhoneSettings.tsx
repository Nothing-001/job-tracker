// Settings → Connections: Job Tracker as an app on your phone, notifications, and your schedule in a calendar app.
import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CalendarInfo, NotificationsInfo } from '../api'
import {
  canPromptInstall,
  currentSubscription,
  deviceLabel,
  isInstalled,
  isIOS,
  matchesKey,
  onPwaChange,
  promptInstall,
  pushSupported,
  subscribe,
} from '../pwa'
import { fmtDateTime } from '../util'
import { CopyButton } from './CopyButton'
import { useConfirm, useToast } from './Feedback'
import Icon from './Icon'
import { Spinner } from './ui'

const LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]']
const onLaptop = () => LOCAL_HOSTS.includes(window.location.hostname)

export default function PhoneSettings() {
  return (
    <>
      <AppAndNotifications />
      <CalendarFeed />
    </>
  )
}

// ------------------------------------------------------------------ the app and its notifications
function AppAndNotifications() {
  const toast = useToast()
  const confirm = useConfirm()
  const [, rerender] = useState(0)
  const [info, setInfo] = useState<NotificationsInfo | null>(null)
  const [mine, setMine] = useState<string | null>(null) // this browser's subscription, if notifications are on here
  const [busy, setBusy] = useState<string | null>(null)

  useEffect(() => onPwaChange(() => rerender((n) => n + 1)), [])
  useEffect(() => {
    api
      .notifications()
      .then(async (n) => {
        setInfo(n)
        if (!pushSupported()) return
        const sub = await currentSubscription()
        if (!sub) return
        if (!matchesKey(sub, n.public_key)) return // made with an old key: turning on again fixes it
        if (!n.devices.some((d) => d.endpoint === sub.endpoint)) {
          // on in the browser but not known here (e.g. removed from another device): re-register quietly
          setInfo(await api.pushSubscribe(sub.toJSON(), deviceLabel()))
        }
        setMine(sub.endpoint)
      })
      .catch((e) => toast.error(e.message))
  }, [toast])

  const run = async (what: string, f: () => Promise<void>) => {
    setBusy(what)
    try {
      await f()
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(null)
    }
  }
  const turnOn = () =>
    run('on', async () => {
      if (!info) return
      const sub = await subscribe(info.public_key)
      setInfo(await api.pushSubscribe(sub.toJSON(), deviceLabel()))
      setMine(sub.endpoint)
      const r = await api.pushTest(sub.endpoint)
      if (r.sent) toast.success('Notifications are on here. A test notification is on its way.')
      else toast.error(r.errors[0] ?? "Notifications are on, but the test didn't go through.")
    })
  const turnOff = () =>
    run('off', async () => {
      const sub = await currentSubscription()
      if (sub) await sub.unsubscribe()
      if (mine) setInfo(await api.pushUnsubscribe(mine))
      setMine(null)
      toast.success('Notifications are off on this device.')
    })
  const test = () =>
    run('test', async () => {
      const r = await api.pushTest(mine ?? '')
      if (r.sent) toast.success('Sent. It should appear within a few seconds.')
      r.errors.forEach((e) => toast.error(e))
      setInfo(await api.notifications())
    })
  const remove = async (id: number, label: string) => {
    if (!(await confirm({ title: `Stop notifications on ${label}?`, message: 'It can turn them on again from its own Settings page.', confirmLabel: 'Stop' }))) return
    run(`rm${id}`, async () => setInfo(await api.pushRemoveDevice(id)))
  }
  const install = () =>
    run('install', async () => {
      if (await promptInstall()) toast.success('Installed. Open Job Tracker from your home screen or app list.')
    })

  const installed = isInstalled()
  const installText = installed
    ? "You're using Job Tracker as an app."
    : canPromptInstall()
      ? 'Adds Job Tracker to your home screen, opening full-screen like an app.'
      : isIOS()
        ? 'In Safari, tap Share, then Add to Home Screen.'
        : onLaptop()
          ? 'Open this page on your phone through the public link to install it there.'
          : "Use your browser's menu: Install app, or Add to Home screen."
  const supported = pushSupported()
  const blocked = supported && Notification.permission === 'denied'
  const others = info?.devices.filter((d) => d.endpoint !== mine) ?? []
  const here = info?.devices.find((d) => d.endpoint === mine)

  return (
    <div className="card">
      <h2>On your phone</h2>
      <div className="setting-row">
        <div className="grow">
          <div className="row-title">
            Install the app {installed && <span className="tag st-ok">Installed</span>}
          </div>
          <div className="muted small-text">{installText}</div>
        </div>
        {!installed && canPromptInstall() && (
          <button className="primary small" onClick={install} disabled={busy === 'install'}>
            <Icon name="download" size={14} /> Install
          </button>
        )}
      </div>
      <div className="setting-row">
        <div className="grow">
          <div className="row-title">
            Notifications {mine && <span className="tag st-ok">On here</span>}
          </div>
          <div className="muted small-text">
            After each automatic check (every 12 hours while your laptop runs Job Tracker), one notification names the
            new postings that reach your minimum score. Nothing is sent when there are none.
            {!supported &&
              (isIOS() && !installed
                ? ' On iPhone, install the app first (Share → Add to Home Screen), then turn notifications on from the app.'
                : " This browser can't show notifications from websites.")}
            {blocked && " Notifications are blocked for this site: allow them in the browser's site settings."}
            {here?.last_error && <div className="error-text">Last attempt: {here.last_error}</div>}
          </div>
        </div>
        <div className="head-actions">
          {!info ? (
            <Spinner />
          ) : mine ? (
            <>
              <button className="small" onClick={test} disabled={!!busy}>
                {busy === 'test' ? <Spinner /> : <Icon name="send" size={14} />} Send a test
              </button>
              <button className="ghost small" onClick={turnOff} disabled={!!busy}>
                Turn off here
              </button>
            </>
          ) : (
            <button className="primary small" onClick={turnOn} disabled={!supported || blocked || !!busy}>
              {busy === 'on' ? <Spinner /> : <Icon name="bolt" size={14} />} Turn on here
            </button>
          )}
        </div>
      </div>
      {others.map((d) => (
        <div className="setting-row" key={d.id}>
          <div className="grow">
            <div className="row-title">{d.label || 'Another device'}</div>
            <div className="muted small-text">
              {d.last_sent_at ? `Last notified ${fmtDateTime(d.last_sent_at + 'Z')}` : `On since ${fmtDateTime(d.created_at + 'Z')}`}
              {d.last_error && ` · ${d.last_error}`}
            </div>
          </div>
          <button className="ghost small danger" onClick={() => remove(d.id, d.label || 'that device')} disabled={busy === `rm${d.id}`}>
            Remove
          </button>
        </div>
      ))}
    </div>
  )
}

// ------------------------------------------------------------------ calendar feed
function CalendarFeed() {
  const toast = useToast()
  const confirm = useConfirm()
  const [info, setInfo] = useState<CalendarInfo | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api.calendar().then(setInfo).catch((e) => toast.error(e.message))
  }, [toast])

  const act = async (f: () => Promise<CalendarInfo>, done?: string) => {
    setBusy(true)
    try {
      setInfo(await f())
      if (done) toast.success(done)
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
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

  const base = onLaptop() ? (info?.public_origin ?? window.location.origin) : window.location.origin
  const url = info?.path ? base + info.path : ''
  const reachable = url.startsWith('https://') && !LOCAL_HOSTS.includes(new URL(url).hostname)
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
          <div className="head-actions" style={{ marginTop: 10 }}>
            <button
              className="primary small"
              disabled={!reachable}
              onClick={() => window.open(`https://calendar.google.com/calendar/r?cid=${encodeURIComponent(webcal)}`, '_blank', 'noopener')}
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
