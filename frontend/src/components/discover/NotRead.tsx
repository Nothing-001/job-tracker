import type { CatalogCompany, SourcesData, SourceStatus } from '../../api'
import { SEP } from '../../util'
import { ExternalLink } from '../ExternalLink'

const SHOWN = 40 // sites named for one reason

const failed = (s: SourceStatus) => s.ok === false && !s.skipped

/** What went wrong, without the company or address the message opens with: sites with the same trouble share it. */
function trouble({ error }: SourceStatus): string {
  const said = (error ?? 'No reason was given.').replace(/^(\S+\.\S+|[^:.]+:) /, '')
  return said[0].toUpperCase() + said.slice(1)
}

/** The careers sites the last check couldn't read, by what went wrong. A company that was read from another of its sites isn't one. */
export function NotRead({ companies, custom }: { companies: CatalogCompany[]; custom: SourcesData['custom'] }) {
  const sites = [
    ...companies.filter((c) => c.sources.every(failed)).map((c) => ({ name: c.name, at: c.sources[0] })),
    ...custom.filter(failed).map((s) => ({ name: s.label, at: s })),
  ]
  if (sites.length === 0) return null
  const byTrouble = new Map<string, typeof sites>()
  for (const s of sites) byTrouble.set(trouble(s.at), [...(byTrouble.get(trouble(s.at)) ?? []), s])
  const groups = [...byTrouble].sort(([, a], [, b]) => b.length - a.length)
  const offline = sites.length * 2 > companies.length + custom.length
  return (
    <div className="card not-read">
      <h2>Not read last time ({sites.length})</h2>
      {offline && <div className="warn-box">That many at once usually means this laptop was offline. The next check asks them all again.</div>}
      {groups.map(([why, of]) => (
        <div key={why}>
          {of.slice(0, SHOWN).map((s, i) => (
            <span key={s.at.token}>
              {i > 0 && SEP}
              <ExternalLink href={s.at.careers_url}>{s.name}</ExternalLink>
            </span>
          ))}
          {of.length > SHOWN && ` and ${of.length - SHOWN} more`}
          <div className="muted small-text">{why}</div>
        </div>
      ))}
      <div className="muted small-text">If a company has moved to a new careers site, copy a job link from it and add it under Settings → Companies.</div>
    </div>
  )
}
