import { useEffect, useState } from 'react'
import { api } from '../../api'
import type { NotificationsInfo } from '../../api'
import { useAction } from '../../hooks'
import { canPromptInstall, currentSubscription, deviceLabel, isInstalled, isIOS, matchesKey, onPwaChange, promptInstall, pushSupported, subscribe } from '../../pwa'
import { fmtUtc, onLaptop } from '../../util'
import { useConfirm, useToast } from '../Feedback'
import Icon from '../Icon'
import { Spinner } from '../ui'
import { NotifyChoices } from './NotifyChoices'

/** Job Tracker as an app on your phone, and notifications: turning them on here, testing them, your other devices. */
export function PhoneApp() {
  const toast = useToast()
  const confirm = useConfirm()
  const [, rerender] = useState(0)
  const [info, setInfo] = useState<NotificationsInfo | null>(null)
  const [mine, setMine] = useState<string | null>(null) // this browser's subscription, if notifications are on here
  const { run, busy, isBusy } = useAction()

  useEffect(() => onPwaChange(() => rerender((n) => n + 1)), [])
  useEffect(() => {
    run(async () => {
      const n = await api.notifications()
      setInfo(n)
      const sub = pushSupported() ? await currentSubscription() : null
      if (!sub || !matchesKey(sub, n.public_key)) return // off here, or made with an old key: turning on again fixes it
      if (!n.devices.some((d) => d.endpoint === sub.endpoint)) {
        // on in the browser but not known here (e.g. removed from another device): re-register quietly
        setInfo(await api.pushSubscribe(sub.toJSON(), deviceLabel()))
      }
      setMine(sub.endpoint)
    }, 'load')
  }, [run])

  const turnOn = () =>
    run(async () => {
      if (!info) return
      const sub = await subscribe(info.public_key)
      setInfo(await api.pushSubscribe(sub.toJSON(), deviceLabel()))
      setMine(sub.endpoint)
      const r = await api.pushTest(sub.endpoint)
      if (r.sent) toast.success('Notifications are on here. A test notification is on its way.')
      else toast.error(r.errors[0] ?? "Notifications are on, but the test didn't go through.")
    }, 'on')
  const turnOff = () =>
    run(async () => {
      const sub = await currentSubscription()
      if (sub) await sub.unsubscribe()
      if (mine) setInfo(await api.pushUnsubscribe(mine))
      setMine(null)
      toast.success('Notifications are off on this device.')
    }, 'off')
  const test = () =>
    run(async () => {
      const r = await api.pushTest(mine ?? '')
      if (r.sent) toast.success('Sent. It should appear within a few seconds.')
      r.errors.forEach((e) => toast.error(e))
      setInfo(await api.notifications())
    }, 'test')
  const remove = async (id: number, label: string) => {
    if (!(await confirm({ title: `Stop notifications on ${label}?`, message: 'It can turn them on again from its own Settings page.', confirmLabel: 'Stop' }))) return
    run(async () => setInfo(await api.pushRemoveDevice(id)), id)
  }
  const install = () =>
    run(async () => {
      if (await promptInstall()) toast.success('Installed. Open Job Tracker from your home screen or app list.')
    }, 'install')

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
          <button className="primary small" onClick={install} disabled={isBusy('install')}>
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
            Your phone hears about new strong matches, problems that need you, and the day ahead, as you choose below.
            Each device you turn on gets every notification.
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
              <button className="small" onClick={test} disabled={busy}>
                {isBusy('test') ? <Spinner /> : <Icon name="send" size={14} />} Send a test
              </button>
              <button className="ghost small" onClick={turnOff} disabled={busy}>
                Turn off here
              </button>
            </>
          ) : (
            <button className="primary small" onClick={turnOn} disabled={!supported || blocked || busy}>
              {isBusy('on') ? <Spinner /> : <Icon name="bolt" size={14} />} Turn on here
            </button>
          )}
        </div>
      </div>
      {others.map((d) => (
        <div className="setting-row" key={d.id}>
          <div className="grow">
            <div className="row-title">{d.label || 'Another device'}</div>
            <div className="muted small-text">
              {d.last_sent_at ? `Last notified ${fmtUtc(d.last_sent_at)}` : `On since ${fmtUtc(d.created_at)}`}
              {d.last_error && ` · ${d.last_error}`}
            </div>
          </div>
          <button className="ghost small danger" onClick={() => remove(d.id, d.label || 'that device')} disabled={isBusy(d.id)}>
            Remove
          </button>
        </div>
      ))}
      {info && (
        <NotifyChoices
          key={JSON.stringify(info.settings)}
          value={info.settings}
          onSave={async (s) => {
            setInfo(await api.notifySettings(s))
            toast.success('Saved.')
          }}
        />
      )}
    </div>
  )
}
