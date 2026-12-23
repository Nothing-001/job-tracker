import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { label } from '../../api'
import type { Application, InboxEmail } from '../../api'
import { idOrNull } from '../../hooks'
import { fmtUtc, joined, safeHref, SEP } from '../../util'
import { ExternalLink } from '../ExternalLink'
import { Options } from '../form'
import Icon from '../Icon'

interface Props {
  em: InboxEmail
  apps: Application[]
  /** Resolves to whether it worked. */
  onLink: (em: InboxEmail, appId: number | null) => Promise<boolean>
  onHide: (em: InboxEmail) => void
}

/** One email: what it was recognised as, what it says, and the application it changed. */
export function EmailRow({ em, apps, onLink, onHide }: Props) {
  const nav = useNavigate()
  const [linking, setLinking] = useState(false)
  const link = safeHref(em.details.link)
  return (
    <div className="card item email" style={{ opacity: em.ignored ? 0.55 : 1 }}>
      <div className="item-main">
        <div className="item-title">
          <span className={`tag k-${em.category}`} title={em.processed_by === 'ai' ? 'Recognised by the AI' : undefined}>{label(em.category)}</span>
          {em.subject || '(no subject)'}
        </div>
        <div className="from muted small-text" title={`To ${em.account_email}`}>
          {fmtUtc(em.received_at)}
          {SEP}
          {em.from_name || em.from_email}
        </div>
        <div className="clamp small-text">{em.details.summary || em.snippet}</div>
        {(em.application_id || em.action || link) && (
          <div className="item-sub">
            {em.application_id && (
              <Link to={`/applications/${em.application_id}`}>
                <Icon name="link" size={13} /> {em.application_label}
              </Link>
            )}
            {em.action && <span>{em.action}</span>}
            {link && <ExternalLink href={link} icon>Open link</ExternalLink>}
          </div>
        )}
        {linking && (
          <div className="row" style={{ marginTop: 10 }}>
            <select aria-label="Application" defaultValue={em.application_id ?? ''}
              onChange={async (e) => (await onLink(em, idOrNull(e.target.value))) && setLinking(false)}>
              <Options of={apps.map((a) => [a.id, joined([a.company, a.role])])} none="Not linked" />
            </select>
            <button className="ghost small" onClick={() => setLinking(false)}>
              Cancel
            </button>
          </div>
        )}
      </div>
      <div className="item-actions">
        <button className="ghost small" onClick={() => setLinking(!linking)} title="Link it to an application">
          <Icon name="link" size={14} /> Link
        </button>
        {em.category !== 'job_alert' && (
          <button className="ghost small" onClick={() => nav(`/outreach?reply=${em.id}`)} title="Draft a reply">
            <Icon name="send" size={14} /> Reply
          </button>
        )}
        <button className="ghost small" onClick={() => onHide(em)}>
          {em.ignored ? 'Unhide' : 'Hide'}
        </button>
      </div>
    </div>
  )
}
