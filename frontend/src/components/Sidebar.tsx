import { useEffect, useState } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { api } from '../api'
import type { SidebarNumbers } from '../api'
import { useAuth } from '../auth'
import { setTheme } from '../theme'
import { ago } from '../util'
import Icon from './Icon'
import { Brand } from './ui'

export interface MenuItem {
  to: string
  icon: string
  label: string
  /** what waits on the page: a number beside its name */
  count?: 'jobs' | 'outreach' | 'alerts'
}

/** The menu, with what waits on each page, and how the AI and your inboxes are doing. */
export function Sidebar({ pages }: { pages: readonly MenuItem[] }) {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const [now, setNow] = useState<SidebarNumbers | null>(null)
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === 'dark')

  // Asked for with every page you open, and every few minutes while one stays open, so an inbox that Google has cut
  // off or a job check that failed doesn't go unnoticed.
  useEffect(() => {
    let here = true
    const ask = () => api.sidebarNumbers().then((n) => here && setNow(n)).catch(() => {})
    ask()
    const again = setInterval(ask, 3 * 60_000)
    return () => {
      here = false
      clearInterval(again)
    }
  }, [pathname])

  const toggleTheme = () => {
    setTheme(dark ? 'light' : 'dark')
    setDark(!dark)
  }
  return (
    <aside className="sidebar">
      <Brand />
      <nav className="nav" aria-label="Main">
        {pages.map((p) => (
          <NavLink key={p.to} to={p.to} end={p.to === '/'} title={p.label}>
            <Icon name={p.icon} />
            <span className="label">{p.label}</span>
            {p.count && now && <Count n={now[p.count]} warn={p.count === 'alerts'} />}
          </NavLink>
        ))}
      </nav>
      <div className="sidebar-foot">
        {now && (
          <>
            <span className={`ai-status ${now.ai_ready ? 'on' : 'off'}`} title={now.ai_detail}>
              AI {now.ai_ready ? 'ready' : 'unavailable'}
            </span>
            <Inboxes now={now} />
          </>
        )}
        <div className="user-row">
          <span className="avatar" aria-hidden="true">
            {user?.name.slice(0, 1).toUpperCase()}
          </span>
          <span className="grow" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {user?.name}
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
  )
}

/** How many things wait on a page, beside its name. */
function Count({ n, warn }: { n: number; warn: boolean }) {
  if (n === 0) return null
  return <span className={warn ? 'count warn' : 'count'} title={warn ? 'Needs attention' : undefined}>{n > 99 ? '99+' : n}</span>
}

/** "Gmail synced 4 min ago" / "Gmail: reconnect needed" / "Gmail not connected", linking to the connections page. */
function Inboxes({ now: { inboxes, gmail_configured } }: { now: SidebarNumbers }) {
  const broken = inboxes.filter((a) => a.status !== 'ok')
  const last = inboxes.map((a) => a.last_synced_at ?? '').sort().pop()
  const [cls, text, title] =
    inboxes.length === 0
      ? ['off', 'Gmail not connected', gmail_configured ? 'Connect an inbox in Settings → Connections' : "Gmail isn't set up yet: see Settings → Connections"]
      : broken.length > 0
        ? ['warn', 'Gmail: reconnect needed', broken.map((a) => `${a.email}: ${a.last_error || 'needs reconnecting'}`).join('\n')]
        : ['on', last ? `Gmail synced ${ago(last)}` : 'Gmail connected', inboxes.map((a) => a.email).join(', ')]
  return (
    <Link to="/settings?tab=connections" className={`ai-status ${cls}`} title={title}>
      {text}
    </Link>
  )
}
