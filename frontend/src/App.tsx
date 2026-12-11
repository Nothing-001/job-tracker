import { lazy, Suspense, useEffect, useState } from 'react'
import type { ComponentType } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { api } from './api'
import type { AIStatus, GmailStatus } from './api'
import { useAuth } from './auth'
import ErrorBoundary from './components/ErrorBoundary'
import Icon from './components/Icon'
import { Spinner } from './components/ui'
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
const AnalyticsPage = page(() => import('./pages/Analytics'))
const ApplicationPage = page(() => import('./pages/ApplicationPage'))
const Discover = page(() => import('./pages/Discover'))
const Inbox = page(() => import('./pages/Inbox'))
const Outreach = page(() => import('./pages/Outreach'))
const Resumes = page(() => import('./pages/Resumes'))
const Settings = page(() => import('./pages/Settings'))
const Upcoming = page(() => import('./pages/Upcoming'))

const NAV = [
  { to: '/', icon: 'board', label: 'Pipeline', end: true },
  { to: '/discover', icon: 'compass', label: 'Discover', count: 'jobs' as const },
  { to: '/inbox', icon: 'inbox', label: 'Inbox' },
  { to: '/outreach', icon: 'send', label: 'Outreach', count: 'outreach' as const },
  { to: '/upcoming', icon: 'calendar', label: 'Upcoming' },
  { to: '/analytics', icon: 'chart', label: 'Analytics' },
  { to: '/resumes', icon: 'file', label: 'Resumes' },
  { to: '/settings', icon: 'settings', label: 'Settings', count: 'alerts' as const },
]

export default function App() {
  const { user, loading, logout } = useAuth()
  const [ai, setAi] = useState<AIStatus | null>(null)
  const [gmail, setGmail] = useState<GmailStatus | null>(null)
  const [counts, setCounts] = useState<{ jobs: number; outreach: number; alerts: number }>({ jobs: 0, outreach: 0, alerts: 0 })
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

  if (loading)
    return (
      <div className="center">
        <Spinner label="Loading…" />
      </div>
    )
  if (!user) return <Login />

  const toggleTheme = () => {
    setTheme(dark ? 'light' : 'dark')
    setDark(!dark)
  }

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand">
          <span className="logo">
            <Icon name="check" size={17} />
          </span>
          <span>Job Tracker</span>
        </div>
        <nav className="nav" aria-label="Main">
          {NAV.map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} title={n.label}>
              <Icon name={n.icon} />
              <span className="label">{n.label}</span>
              {n.count && counts[n.count] > 0 && <span className={n.count === 'alerts' ? 'count warn' : 'count'} title={n.count === 'alerts' ? 'Needs attention' : undefined}>{counts[n.count] > 99 ? '99+' : counts[n.count]}</span>}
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
          <Suspense
            fallback={
              <div className="center">
                <Spinner label="Loading…" />
              </div>
            }
          >
          <Routes>
            <Route path="/" element={<Board />} />
            <Route path="/applications/:id" element={<ApplicationPage />} />
            <Route path="/discover" element={<Discover />} />
            <Route path="/inbox" element={<Inbox />} />
            <Route path="/outreach" element={<Outreach />} />
            <Route path="/upcoming" element={<Upcoming />} />
            <Route path="/analytics" element={<AnalyticsPage />} />
            <Route path="/resumes" element={<Resumes />} />
            <Route path="/settings" element={<Settings />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
          </Suspense>
        </ErrorBoundary>
      </main>
    </div>
  )
}

/** "Gmail synced 4 min ago" / "Gmail: reconnect needed" / "Gmail not connected", linking to the connections page. */
function GmailState({ status }: { status: GmailStatus }) {
  const broken = status.accounts.filter((a) => a.status !== 'ok')
  const last = status.accounts
    .map((a) => a.last_synced_at)
    .filter((t): t is string => !!t)
    .sort()
    .pop()
  const [cls, text, title] =
    status.accounts.length === 0
      ? ['off', 'Gmail not connected', status.configured ? 'Connect an inbox in Settings → Connections' : 'Gmail isn\'t set up yet: see Settings → Connections']
      : broken.length > 0
        ? ['warn', 'Gmail: reconnect needed', broken.map((a) => `${a.email}: ${a.last_error || 'needs reconnecting'}`).join('\n')]
        : ['on', last ? `Gmail synced ${ago(last + 'Z')}` : 'Gmail connected', status.accounts.map((a) => a.email).join(', ')]
  return (
    <Link to="/settings?tab=connections" className={`ai-status ${cls}`} title={title}>
      {text}
    </Link>
  )
}
