import type { ReactNode } from 'react'
import { label } from '../../api'
import type { Draft } from '../../api'
import { glides } from '../../motion'
import { fmtUtc } from '../../util'
import { Skeleton } from '../ui'

/** Drafts, or the emails that were sent or tried. `empty` is what to say when there are none. */
export function DraftList({ drafts, empty, onOpen }: { drafts: Draft[] | null; empty: ReactNode; onOpen: (d: Draft) => void }) {
  if (drafts === null) return <Skeleton />
  if (drafts.length === 0) return empty
  return (
    <div className="list" ref={glides}>
      {drafts.map((d) => (
        <DraftRow key={d.id} d={d} onOpen={() => onOpen(d)} />
      ))}
    </div>
  )
}

function DraftRow({ d, onOpen }: { d: Draft; onOpen: () => void }) {
  return (
    <div className="card item" onClick={onOpen} style={{ cursor: d.status === 'sent' ? 'default' : 'pointer' }}>
      <div className="item-main">
        <div className="item-title">
          <span className={`tag st-${d.status}`}>{d.status === 'draft' ? label(d.kind) : d.status}</span>
          {d.subject}
        </div>
        <div className="item-sub">
          <span>To {d.to_name ? `${d.to_name} <${d.to_email}>` : d.to_email}</span>
          {d.account_email && <span>· from {d.account_email}</span>}
          {d.application_label && <span>· {d.application_label}</span>}
          <span>· {fmtUtc((d.sent_at ?? d.created_at))}</span>
        </div>
        <div className="item-body muted clamp">{d.body}</div>
        {d.error && <div className="fail-text small-text">{d.error}</div>}
      </div>
    </div>
  )
}
