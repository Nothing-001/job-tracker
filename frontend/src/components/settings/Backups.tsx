import type { ReactNode } from 'react'
import { api } from '../../api'
import type { BackupStatus } from '../../api'
import { useLoad } from '../../hooks'
import { fmtDateTime, plural } from '../../util'
import Icon from '../Icon'
import { Row } from '../ui'

const mb = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`

/** The daily copy of the database: when it was made, whether it checked out, whether it reached OneDrive. */
export function Backups() {
  const { data: b } = useLoad(api.backups, 'quiet') // only the owner's account sees this
  if (!b) return null
  return (
    <div className="card">
      <h2>Backups</h2>
      <Checked title="Daily copy of your data" ok={b.problem ? false : b.newest ? true : null} good="Checked" bad="Failing">
        {!b.enabled
          ? 'Backups are off (BACKUP_KEEP is 0, or the database isn’t a SQLite file).'
          : b.newest
            ? `Newest: ${fmtDateTime(b.newest.at)} · ${mb(b.newest.bytes)} · ${b.count} kept in backend\\data\\backups. Each copy is opened and checked as soon as it's made.`
            : 'The first copy is made within a few minutes of the app starting.'}
        {b.mirror && b.newest && (
          <div>{b.mirrored ? 'Also copied to ' : 'Not yet copied to '}{b.mirror}</div>
        )}
        {b.problem && <div className="fail-text">{b.problem}</div>}
      </Checked>
      {b.newest && <Restore r={b.restore} />}
    </div>
  )
}

/** The weekly rehearsal: a copy of the newest backup opened with the app (backend/app/check_restore.py). */
function Restore({ r }: { r: BackupStatus['restore'] }) {
  return (
    <Checked title="Restore check" ok={r && r.ok} good="Passed" bad="Failed">
      {!r
        ? 'Once a week the app opens a copy of the newest backup, as a restore would, and checks every page loads. The first check runs shortly after the app starts.'
        : r.ok
          ? `${fmtDateTime(r.checked_at)}: a copy of ${r.copy} opened in the app with ${plural(r.rows?.applications ?? 0, 'application')} and ${plural(r.rows?.job_postings ?? 0, 'job')}, and ${r.pages_ok} of ${r.pages} pages loaded. Checked weekly.`
          : `${fmtDateTime(r.checked_at)}: ${r.problems[0] ?? 'it failed'}`}
      {r?.warnings.map((w) => (
        <div key={w}>{w}</div>
      ))}
    </Checked>
  )
}

/** Something that's checked: `ok` is null before the first time. */
function Checked({ title, ok, good, bad, children }: { title: string; ok: boolean | null; good: string; bad: string; children: ReactNode }) {
  return (
    <Row title={title} tag={ok !== null && <span className={`tag ${ok ? 'st-ok' : 'st-failed'}`}>{ok ? good : bad}</span>}
      actions={ok !== null && <Icon name={ok ? 'check' : 'x'} />}>
      {children}
    </Row>
  )
}
