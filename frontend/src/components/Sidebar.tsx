import { useEffect, useState } from 'react'
import type { MouseEvent } from 'react'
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

const IN_BAR = 4 // pages with a place in a phone's bar

/**
 * The menu, with what waits on each page, and how the AI and your inboxes are doing. On a phone it's a bar at the bottom with
 * the first pages; the others, and the foot of the menu, open above it when you press More.
 */
export function Sidebar({ pages }: { pages: readonly MenuItem[] }) {
  const { user, logout } = useAuth()
  const { pathname } = useLocation()
  const [now, setNow] = useState<SidebarNumbers | null>(null)
  const [more, setMore] = useState(false)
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
  const entry = (p: MenuItem) => (
    <NavLink key={p.to} to={p.to} end={p.to === '/'} title={p.label}>
      <Icon name={p.icon} />
      <span>{p.label}</span>
      {p.count && now && <Count n={now[p.count]} warn={p.count === 'alerts'} />}
    </NavLink>
  )
  const closes = (e: MouseEvent) => e.target === e.currentTarget || (e.target as Element).closest('a') // beside what More opened, or a page
  return (
    <aside className={`sidebar ${more ? 'open' : ''}`} onClick={(e) => closes(e) && setMore(false)}>
      <Brand />
      <nav aria-label="Main">
        <div className="nav">
          {pages.slice(0, IN_BAR).map(entry)}
          <button className="more" onClick={() => setMore(!more)} aria-expanded={more}>
            <Icon name="more" />
            <span>More</span>
            {now && <Count n={now.outreach + now.alerts} warn={now.alerts > 0} />}
          </button>
        </div>
        <div className="sheet">
          <div className="nav rest">{pages.slice(IN_BAR).map(entry)}</div>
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
        </div>
      </nav>
    </aside>
  )
}

/** How many things wait on a page, beside its name. */
function Count({ n, warn }: { n: number; warn: boolean }) {
  if (n === 0) return null
  return <span className={warn ? 'count warn' : 'count'} title={warn ? 'Needs attention' : undefined}>{n > 99 ? '99+' : n}</span>
}

/** "Gmail synced 4 min ago" / "Gmail: reconnect needed" / "Gmail not connected", linking to its settings. */
function Inboxes({ now: { inboxes, gmail_configured } }: { now: SidebarNumbers }) {
  const broken = inboxes.filter((a) => a.status !== 'ok')
  const last = inboxes.map((a) => a.last_synced_at ?? '').sort().pop()
  const [cls, text, title] =
    inboxes.length === 0
      ? ['off', 'Gmail not connected', gmail_configured ? 'Connect an inbox in Settings → Gmail' : "Gmail isn't set up yet: see Settings → Gmail"]
      : broken.length > 0
        ? ['warn', 'Gmail: reconnect needed', broken.map((a) => `${a.email}: ${a.last_error || 'needs reconnecting'}`).join('\n')]
        : ['on', last ? `Gmail synced ${ago(last)}` : 'Gmail connected', inboxes.map((a) => a.email).join(', ')]
  return (
    <Link to="/settings?tab=gmail" className={`ai-status ${cls}`} title={title}>
      {text}
    </Link>
  )
}
