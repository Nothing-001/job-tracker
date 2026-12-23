import { lazy, Suspense, useEffect, useState } from 'react'
import type { ComponentType } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import type { AIStatus, GmailStatus } from './api'
import { useAuth } from './auth'
import ErrorBoundary from './components/ErrorBoundary'
import Icon from './components/Icon'
import { Brand, Loading } from './components/ui'
import Board from './pages/Board'
import Login from './pages/Login'
import { setTheme } from './theme'
import { ago } from './util'

// Pages other than the board load the first time they're opened, so the first visit (often over the phone link)
// downloads less. If a newer build replaced the file this tab knew about, reload once to pick up the new one.
const page = (load: () => Promise<{ default: ComponentType }>) =>
  lazy(() =>
    load().catch((e: unknown) => {
      try {
        if (!sessionStorage.getItem('jt-reloaded')) {
          sessionStorage.setItem('jt-reloaded', '1')
          window.location.reload()
        }
      } catch {
        // no session storage: let the error boundary show the problem
      }
      throw e
    }),
  )

const PAGES = [
  { to: '/', icon: 'board', label: 'Pipeline', Page: Board },
  { to: '/discover', icon: 'compass', label: 'Discover', count: 'jobs', Page: page(() => import('./pages/Discover')) },
  { to: '/inbox', icon: 'inbox', label: 'Inbox', Page: page(() => import('./pages/Inbox')) },
  { to: '/outreach', icon: 'send', label: 'Outreach', count: 'outreach', Page: page(() => import('./pages/Outreach')) },
  { to: '/upcoming', icon: 'calendar', label: 'Upcoming', Page: page(() => import('./pages/Upcoming')) },
  { to: '/analytics', icon: 'chart', label: 'Analytics', Page: page(() => import('./pages/Analytics')) },
  { to: '/resumes', icon: 'file', label: 'Resumes', Page: page(() => import('./pages/Resumes')) },
  { to: '/settings', icon: 'settings', label: 'Settings', count: 'alerts', Page: page(() => import('./pages/Settings')) },
] as const
const ApplicationPage = page(() => import('./pages/ApplicationPage'))

export default function App() {
  const { user, loading, logout } = useAuth()
  const [ai, setAi] = useState<AIStatus | null>(null)
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [counts, setCounts] = useState({ jobs: 0, outreach: 0, alerts: 0 })
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === 'dark')
  const location = useLocation()

  useEffect(() => {
    if (!user) return
    api.aiStatus().then(setAi).catch(() => setAi(null))
  }, [user])

  // Inbox connection in the sidebar, so a connection Google has cut off doesn't go unnoticed. Refreshed on
  // navigation and every few minutes (the server syncs every 15).
  useEffect(() => {
    if (!user) return
    let alive = true
    const load = () => api.gmailStatus().then((g) => alive && setGmail(g)).catch(() => {})
    load()
    const t = setInterval(load, 3 * 60_000)
    return () => {
      alive = false
      clearInterval(t)
    }
  }, [user, location.pathname])

  // Badge counts in the sidebar: strong new matches, outreach suggestions, and problems that need attention
  // (on Settings). Refreshed on navigation.
  useEffect(() => {
    if (!user) return
    let alive = true
    Promise.all([api.jobCount(), api.suggestions(), api.alerts().catch(() => [])])
      .then(([jobs, sugg, alerts]) => {
        if (alive) setCounts({ jobs: jobs.strong, outreach: sugg.length, alerts: alerts.length })
      })
      .catch(() => {})
    return () => {
      alive = false
    }
  }, [user, location.pathname])

  if (loading) return <Loading />
  if (!user) return <Login />

  const toggleTheme = () => {
    setTheme(dark ? 'light' : 'dark')
    setDark(!dark)
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <Brand />
        <nav className="nav" aria-label="Main">
          {PAGES.map((p) => (
            <NavLink key={p.to} to={p.to} end={p.to === '/'} title={p.label}>
              <Icon name={p.icon} />
              <span className="label">{p.label}</span>
              {'count' in p && <Count n={counts[p.count]} warn={p.count === 'alerts'} />}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-foot">
          {ai && (
            <span className={`ai-status ${ai.available ? 'on' : 'off'}`} title={ai.detail}>
              AI {ai.available ? 'ready' : 'unavailable'}
            </span>
          )}
          {gmail && <GmailState status={gmail} />}
          <div className="user-row">
            <span className="avatar" aria-hidden="true">
              {user.name.slice(0, 1).toUpperCase()}
            </span>
            <span className="grow" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {user.name}
            </span>
            <button className="icon-btn theme-btn" onClick={toggleTheme} title={dark ? 'Light theme' : 'Dark theme'} aria-label="Toggle theme">
              <Icon name={dark ? 'sun' : 'moon'} />
            </button>
            <button className="icon-btn" onClick={logout} title="Log out" aria-label="Log out">
              <Icon name="logout" />
            </button>
          </div>
        </div>
      </aside>
      <main>
        <ErrorBoundary key={location.pathname}>
          <Suspense fallback={<Loading />}>
            <Routes>
              {PAGES.map(({ to, Page }) => (
                <Route key={to} path={to} element={<Page />} />
              ))}
              <Route path="/applications/:id" element={<ApplicationPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  )
}

/** How many things wait on a page, beside its name. */
function Count({ n, warn }: { n: number; warn: boolean }) {
  if (n === 0) return null
  return <span className={warn ? 'count warn' : 'count'} title={warn ? 'Needs attention' : undefined}>{n > 99 ? '99+' : n}</span>
}

/** "Gmail synced 4 min ago" / "Gmail: reconnect needed" / "Gmail not connected", linking to the connections page. */
function GmailState({ status }: { status: GmailStatus }) {
  const broken = status.accounts.filter((a) => a.status !== 'ok')
  const last = status.accounts.map((a) => a.last_synced_at ?? '').sort().pop()
  const [cls, text, title] =
    status.accounts.length === 0
      ? ['off', 'Gmail not connected', status.configured ? 'Connect an inbox in Settings → Connections' : "Gmail isn't set up yet: see Settings → Connections"]
      : broken.length > 0
        ? ['warn', 'Gmail: reconnect needed', broken.map((a) => `${a.email}: ${a.last_error || 'needs reconnecting'}`).join('\n')]
        : ['on', last ? `Gmail synced ${ago(last)}` : 'Gmail connected', status.accounts.map((a) => a.email).join(', ')]
  return (
    <Link to="/settings?tab=connections" className={`ai-status ${cls}`} title={title}>
      {text}
    </Link>
  )
}
