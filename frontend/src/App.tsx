import { useEffect, useState } from 'react'
import type { ComponentType } from 'react'
import { Navigate, Route, Routes, ScrollRestoration, useLocation } from 'react-router-dom'
import { useAuth } from './auth'
import ErrorBoundary from './components/ErrorBoundary'
import { Sidebar } from './components/Sidebar'
import { Loading } from './components/ui'
import { fades, useWay } from './motion'
import Board from './pages/Board'
import Login from './pages/Login'
import { noteAddress } from './trail'
import { remembered } from './util'

/** A newer build may have replaced the file this tab knew about: reload to pick that up, but only once. */
function reloaded(): boolean {
  const before = remembered('jt-reloaded', 'sessionStorage')
  if (before.get()) return false
  before.set('1')
  window.location.reload()
  return true
}

/**
 * A page whose code is fetched when it's needed, so the first visit (often over the phone link) downloads less. The page
 * you open first is fetched along with the app, and the rest once that one is up. This does what React's lazy() does,
 * without its wait: React holds a page back for 300 ms after "Loading…" has shown, even when it's there.
 */
function page(load: () => Promise<{ default: ComponentType }>) {
  let Page: ComponentType | null = null
  const ready = async () => {
    Page ??= (await load()).default
  }
  function Later() {
    const [, redraw] = useState(false)
    const [failed, setFailed] = useState<Error | null>(null)
    useEffect(() => {
      if (!Page) ready().then(() => redraw(true), (e: Error) => reloaded() || setFailed(e))
    }, [])
    if (failed) throw failed // for the error boundary to show
    return Page ? <Page /> : <Loading />
  }
  return Object.assign(Later, { ready })
}

const PAGES = [
  { to: '/', icon: 'board', label: 'Pipeline', Page: Board },
  { to: '/discover', icon: 'compass', label: 'Discover', count: 'jobs', Page: page(() => import('./pages/Discover')) },
  { to: '/inbox', icon: 'inbox', label: 'Inbox', Page: page(() => import('./pages/Inbox')) },
  { to: '/upcoming', icon: 'calendar', label: 'Upcoming', Page: page(() => import('./pages/Upcoming')) },
  { to: '/outreach', icon: 'send', label: 'Outreach', count: 'outreach', Page: page(() => import('./pages/Outreach')) },
  { to: '/analytics', icon: 'chart', label: 'Analytics', Page: page(() => import('./pages/Analytics')) },
  { to: '/resumes', icon: 'file', label: 'Resumes', Page: page(() => import('./pages/Resumes')) },
  { to: '/settings', icon: 'settings', label: 'Settings', count: 'alerts', Page: page(() => import('./pages/Settings')) },
] as const
const ApplicationPage = page(() => import('./pages/ApplicationPage'))

const FETCHED = [ApplicationPage, ...PAGES.map((p) => p.Page).filter((p) => 'ready' in p)]
const quietly = (p: { ready: () => Promise<void> }) => void p.ready().catch(() => {}) // asked again when it's opened
const { pathname: opened } = window.location
if (opened.startsWith('/applications/')) quietly(ApplicationPage)
for (const p of PAGES) if (p.to === opened && 'ready' in p.Page) quietly(p.Page)

export default function App() {
  const { user, loading } = useAuth()
  const { pathname, search } = useLocation()
  const way = useWay(pathname, pathname.split('/').length) // an application lies behind the list you open it from
  useEffect(() => noteAddress(pathname + search), [pathname, search])
  useEffect(() => {
    if (!user) return
    const later = setTimeout(() => FETCHED.forEach(quietly), 2500) // once this page has what it shows
    return () => clearTimeout(later)
  }, [user])
  if (loading) return <Loading />
  if (!user) return <Login />
  return (
    <div className="shell">
      <Sidebar pages={PAGES} />
      <main data-way={way}>
        <div key={pathname} ref={fades}>
          <ErrorBoundary>
            <Routes>
              {PAGES.map(({ to, Page }) => (
                <Route key={to} path={to} element={<Page />} />
              ))}
              <Route path="/applications/:id" element={<ApplicationPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </ErrorBoundary>
        </div>
      </main>
      <ScrollRestoration />
    </div>
  )
}
