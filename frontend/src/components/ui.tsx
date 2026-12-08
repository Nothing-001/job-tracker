import type { ReactNode } from 'react'
import Icon from './Icon'

export function Spinner({ label }: { label?: string }) {
  return (
    <span className="spinner-wrap" role="status">
      <span className="spinner" aria-hidden="true" />
      {label && <span className="muted">{label}</span>}
    </span>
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
    <div className="empty-state">
      <div className="empty-icon">
        <Icon name={icon} size={22} />
      </div>
      <h3>{title}</h3>
      {children && <div className="muted">{children}</div>}
      {action && <div className="empty-action">{action}</div>}
    </div>
  )
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { k: T; label: ReactNode }[]; value: T; onChange: (v: T) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.k} role="tab" aria-selected={value === t.k} className={`tab ${value === t.k ? 'on' : ''}`} onClick={() => onChange(t.k)}>
          {t.label}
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

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="skeleton-list" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" />
      ))}
    </div>
  )
}
