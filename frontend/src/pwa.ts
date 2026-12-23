// The site as an app on your phone: its service worker, the browser's "Install" prompt, and notifications.

interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>
  userChoice: Promise<{ outcome: 'accepted' | 'dismissed' }>
}

let installPrompt: InstallPromptEvent | null = null
const listeners = new Set<() => void>()
const changed = () => listeners.forEach((f) => f())

/** Called once at start-up: the browser offers installing only once per page load, so its offer is kept here. */
export function initPwa() {
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault() // offered from Settings rather than as a banner over the app
    installPrompt = e as InstallPromptEvent
    changed()
  })
  window.addEventListener('appinstalled', () => {
    installPrompt = null
    changed()
  })
  if ('serviceWorker' in navigator && import.meta.env.PROD) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(() => {
        /* not available here (e.g. a private window): the site works the same without it */
      })
    })
  }
}

export function onPwaChange(f: () => void): () => void {
  listeners.add(f)
  return () => {
    listeners.delete(f)
  }
}

export const isInstalled = () =>
  window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true

export const isIOS = () =>
  /iPhone|iPad|iPod/.test(navigator.userAgent) || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1)

export const canPromptInstall = () => installPrompt !== null

export async function promptInstall(): Promise<boolean> {
  const p = installPrompt
  if (!p) return false
  await p.prompt()
  const { outcome } = await p.userChoice
  installPrompt = null
  changed()
  return outcome === 'accepted'
}

// ------------------------------------------------------------------ notifications
export const pushSupported = () =>
  window.isSecureContext && 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

async function worker(): Promise<ServiceWorkerRegistration | null> {
  if (!('serviceWorker' in navigator)) return null
  const timeout = new Promise<null>((resolve) => setTimeout(() => resolve(null), 6000))
  return Promise.race([navigator.serviceWorker.ready, timeout])
}

export async function currentSubscription(): Promise<PushSubscription | null> {
  const reg = await worker()
  return reg ? reg.pushManager.getSubscription() : null
}

const toBytes = (b64url: string) => {
  const b64 = b64url.replace(/-/g, '+').replace(/_/g, '/') + '='.repeat((4 - (b64url.length % 4)) % 4)
  return Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))
}

const toB64url = (buf: ArrayBuffer) =>
  btoa(String.fromCharCode(...new Uint8Array(buf)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')

/** Whether this browser's subscription was made with the server's current key (it changes only if data/ is lost). */
export function matchesKey(sub: PushSubscription, publicKey: string): boolean {
  const key = sub.options.applicationServerKey
  return !!key && toB64url(key) === publicKey
}

export async function subscribe(publicKey: string): Promise<PushSubscription> {
  const permission = await Notification.requestPermission()
  if (permission !== 'granted')
    throw new Error(
      permission === 'denied'
        ? "Notifications are blocked for this site. Allow them in the browser's site settings, then try again."
        : "Notifications weren't allowed.",
    )
  const reg = await worker()
  if (!reg) throw new Error("This browser didn't start the site's background helper. Reload the page and try again.")
  const old = await reg.pushManager.getSubscription()
  if (old && !matchesKey(old, publicKey)) await old.unsubscribe()
  return reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: toBytes(publicKey) })
}

const SYSTEMS = [[/Android/, 'Android'], [/iPhone|iPod/, 'iPhone'], [/Windows/, 'Windows'], [/Mac OS X/, 'Mac'], [/Linux|CrOS/, 'Linux']] as const
const BROWSERS = [
  [/Edg(A|iOS)?\//, 'Edge'], [/SamsungBrowser/, 'Samsung Internet'], [/Firefox|FxiOS/, 'Firefox'], [/OPR\//, 'Opera'], [/Chrome|CriOS/, 'Chrome'],
  [/Safari/, 'Safari'],
] as const
/** The first of these this browser says it is. */
const saysItIs = (names: readonly (readonly [RegExp, string])[]) => names.find(([pattern]) => pattern.test(navigator.userAgent))?.[1]

/** "Android · Chrome", "iPhone · Safari (app)": how this device is listed in Settings. */
export function deviceLabel(): string {
  const iPad = isIOS() && !/iPhone|iPod/.test(navigator.userAgent) // which may say it's a Mac
  return `${iPad ? 'iPad' : (saysItIs(SYSTEMS) ?? 'Device')} · ${saysItIs(BROWSERS) ?? 'Browser'}${isInstalled() ? ' (app)' : ''}`
}
