import { useLayoutEffect, useRef, useState } from 'react'
import type { MouseEvent, ReactNode } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { fades } from '../motion'
import { cameFrom } from '../trail'
import Icon from './Icon'

/** The app's name and mark. */
export function Brand({ className = '' }: { className?: string }) {
  return (
    <div className={`brand ${className}`.trim()}>
      <span className="logo" aria-hidden="true">J</span>
      <span>Job Tracker</span>
    </div>
  )
}

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="spinner-wrap" role="status">
      <span className="spinner" aria-hidden="true" />
      {label && <span className="muted">{label}</span>}
    </span>
  )
}

/** While a page is on its way: in the middle of the screen, or of `height`. */
export function Loading({ height }: { height?: number }) {
  return (
    <div className="center on-its-way" style={{ minHeight: height }}>
      <Spinner label="Loading…" />
    </div>
  )
}

/** Leads back to the list a page was opened from: a step back, if that's where you came from. */
export function Back({ to, children }: { to: string; children: ReactNode }) {
  const nav = useNavigate()
  const step = (e: MouseEvent) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || !cameFrom(to)) return
    e.preventDefault()
    nav(-1)
  }
  return (
    <Link to={to} className="back" onClick={step}>
      <Icon name="arrowLeft" size={16} /> {children}
    </Link>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="muted subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  )
}

export function EmptyState({ icon = 'sparkle', title, children, action }: { icon?: string; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty-state" ref={fades}>
      <div className="empty-icon">
        <Icon name={icon} size={22} />
      </div>
      <h3>{title}</h3>
      {children && <div className="muted">{children}</div>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  )
}

/** A row of tabs or filters: it says where the one that's on is, for the line under a tab, and keeps that in its middle on a phone. */
function useOn(value: string, names: readonly string[]) {
  const row = useRef<HTMLDivElement>(null)
  const words = names.join() // a tab's name can grow: Drafts (2)
  const last = useRef<HTMLElement | null>(null)
  useLayoutEffect(() => {
    const [all, on] = [row.current!, row.current!.querySelector<HTMLElement>('.on')]
    if (!on) return
    const from = on.offsetLeft - all.offsetLeft
    all.style.setProperty('--on-from', `${from}px`)
    all.style.setProperty('--on-width', `${on.offsetWidth}px`)
    if (on !== last.current) all.scrollTo({ left: from - (all.clientWidth - on.offsetWidth) / 2, behavior: last.current ? 'auto' : 'instant' })
    last.current = on
  }, [value, words])
  return row
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { k: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  const row = useOn(value, tabs.map((t) => t.label))
  return (
    <div className="tabs" role="tablist" ref={row}>
      {tabs.map((t) => (
        <button key={t.k} role="tab" aria-selected={value === t.k} className={`tab ${value === t.k ? 'on' : ''}`} onClick={() => onChange(t.k)}>
          {t.label}
        </button>
      ))}
    </div>
  )
}

/** The buttons that show part of a list. */
export function Filters<T extends string>({ of, value, onChange }: { of: readonly (readonly [T, string])[]; value: T; onChange: (v: T) => void }) {
  const row = useOn(value, of.map(([, name]) => name))
  return (
    <div className="filter-row" ref={row}>
      {of.map(([k, name]) => (
        <button key={k} className={`filter ${value === k ? 'on' : ''}`} onClick={() => onChange(k)}>
          {name}
        </button>
      ))}
    </div>
  )
}

export function ScorePill({ score, ai, title }: { score: number; ai?: boolean; title?: string }) {
  const s = Math.round(score)
  const tone = s >= 75 ? 'good' : s >= 50 ? 'mid' : 'low'
  return (
    <span className={`score-pill ${tone}`} title={title ?? (ai ? 'AI match score' : 'Keyword match score (AI score pending)')}>
      {ai && <Icon name="sparkle" size={12} />}
      {s}
    </span>
  )
}

/** Where a list will be, if it's not there at once. */
export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-list on-its-way" aria-hidden="true" ref={fades}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  )
}

/** One figure in a strip of them (.summary), which can open the page it's about. `words` are shown smaller than a number. */
export function Figure({ name, value, words, note, to }: { name: ReactNode; value?: number; words?: string | null; note?: ReactNode; to?: string }) {
  const inside = (
    <>
      <span className="label">{name}</span>
      {words ? <span className="next-up">{words}</span> : <span className="summary-v" key={value}>{value ?? '—'}</span>}
      {note && <span className="muted small-text">{note}</span>}
    </>
  )
  return to ? <Link className="card" to={to}>{inside}</Link> : <div className="card">{inside}</div>
}

/** A card that says in one line what it holds, and shows it once you open it. What's inside is only made then. */
export function Fold({ title, note, children }: { title: string; note: ReactNode; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="card fold" onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>
        <h2>{title}</h2>
        <span className="muted small-text">{note}</span>
      </summary>
      {open && children}
    </details>
  )
}

/** One line of a settings card: what it is, how it stands, and what you can do about it. */
export function Row({ title, tag, children, actions }: { title: ReactNode; tag?: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="setting-row">
      <div className="grow">
        <div className="row-title">
          {title} {tag}
        </div>
        <div className="muted small-text">{children}</div>
      </div>
      {actions && <div className="head-actions">{actions}</div>}
    </div>
  )
}
