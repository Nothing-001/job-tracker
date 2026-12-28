import { useEffect, useState } from 'react'
import { api } from '../../api'
import type { NotificationsInfo } from '../../api'
import { useAction } from '../../hooks'
import { canPromptInstall, currentSubscription, deviceLabel, isInstalled, isIOS, matchesKey, onPwaChange, promptInstall, pushSupported, subscribe } from '../../pwa'
import { fmtUtc, onLaptop } from '../../util'
import { useToast } from '../Feedback'
import Icon from '../Icon'
import { Row, Spinner } from '../ui'
import { NotifyChoices } from './NotifyChoices'

/** Job Tracker as an app on your phone, and notifications: turning them on here, testing them, your other devices. */
export function PhoneApp() {
  const toast = useToast()
  const [, rerender] = useState(0)
  const [info, setInfo] = useState<NotificationsInfo | null>(null)
  const [mine, setMine] = useState<string | null>(null) // this browser's subscription, if notifications are on here
  const { run, runIf, busy, isBusy } = useAction()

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
  const remove = (id: number, label: string) =>
    runIf(
      { title: `Stop notifications on ${label}?`, message: 'It can turn them on again from its own Settings page.', yes: 'Stop' },
      async () => setInfo(await api.pushRemoveDevice(id)),
      id,
    )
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
          ? 'Open this page on your phone, through your public or private link, to install it there.'
          : "Use your browser's menu: Install app, or Add to Home screen."
  const supported = pushSupported()
  const blocked = supported && Notification.permission === 'denied'
  const others = info?.devices.filter((d) => d.endpoint !== mine) ?? []
  const here = info?.devices.find((d) => d.endpoint === mine)

  return (
    <>
      <div className="card">
        <h2>On this device</h2>
        <Row title="Install the app" tag={installed && <span className="tag st-ok">Installed</span>}
          actions={!installed && canPromptInstall() && (
            <button className="primary small" onClick={install} disabled={isBusy('install')}>
              <Icon name="download" size={14} /> Install
            </button>
          )}>
          {installText}
        </Row>
        <Row title="Notifications" tag={mine && <span className="tag st-ok">On here</span>}
          actions={
            !info ? (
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
            )
          }>
          New strong matches, problems that need you, and the day ahead. Turn them on once on each device that should get them.
          {!supported &&
            (isIOS() && !installed
              ? ' On iPhone, install the app first (Share → Add to Home Screen), then turn notifications on from the app.'
              : " This browser can't show notifications from websites.")}
          {blocked && " Notifications are blocked for this site: allow them in the browser's site settings."}
          {here?.last_error && <div className="fail-text">Last attempt: {here.last_error}</div>}
        </Row>
        {others.map((d) => (
          <Row key={d.id} title={d.label || 'Another device'}
            actions={
              <button className="ghost small danger" onClick={() => remove(d.id, d.label || 'that device')} disabled={isBusy(d.id)}>
                Remove
              </button>
            }>
            {d.last_sent_at ? `Last notified ${fmtUtc(d.last_sent_at)}` : `On since ${fmtUtc(d.created_at)}`}
            {d.last_error && ` · ${d.last_error}`}
          </Row>
        ))}
      </div>
      <div className="card">
        <h2>What you're told</h2>
        {info && (
          <NotifyChoices
            saved={info.settings}
            send={async (s) => {
              const now = await api.notifySettings(s)
              setInfo(now)
              return now.settings
            }}
          />
        )}
      </div>
    </>
  )
}
