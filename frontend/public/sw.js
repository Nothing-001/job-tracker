// Job Tracker's service worker. It does two things and caches nothing else:
// 1. When your laptop can't be reached, pages open a short explanation (offline.html) that retries by itself,
//    instead of the browser's "took too long to respond" after a minute.
// 2. Shows notifications (new strong matches) and opens the right page when you tap one.
// Data (/api/...) is never stored here.

const CACHE = 'jt-offline-v1'
const OFFLINE = '/offline.html'
const WAIT_MS = 15000 // a page that hasn't started arriving by then gets the explanation

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.add(new Request(OFFLINE, { cache: 'reload' })))
      .then(() => self.skipWaiting()),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('jt-') && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.mode !== 'navigate' || req.method !== 'GET') return
  const url = new URL(req.url)
  if (url.origin !== self.location.origin || url.pathname.startsWith('/api/')) return // e.g. Google's sign-in return
  event.respondWith(
    withTimeout(fetch(req), WAIT_MS)
      // 502/504: the public link answered but Job Tracker on the laptop didn't
      .then((res) => (res.status === 502 || res.status === 504 ? Promise.reject(new Error(String(res.status))) : res))
      .catch(() => caches.match(OFFLINE).then((page) => page || Response.error())),
  )
})

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('timeout')), ms)
    promise.then(
      (value) => {
        clearTimeout(timer)
        resolve(value)
      },
      (error) => {
        clearTimeout(timer)
        reject(error)
      },
    )
  })
}

self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data ? event.data.text() : '' }
  }
  event.waitUntil(
    self.registration.showNotification(data.title || 'Job Tracker', {
      body: data.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/badge-96.png',
      tag: data.tag || 'job-tracker',
      renotify: true,
      data: { url: data.url || '/' },
    }),
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL((event.notification.data && event.notification.data.url) || '/', self.location.origin).href
  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windows) => {
      const open = windows.find((w) => new URL(w.url).origin === self.location.origin)
      if (!open) return self.clients.openWindow(target)
      return open
        .focus()
        .then((w) => w.navigate(target))
        .catch(() => self.clients.openWindow(target))
    }),
  )
})
