import { useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import { failing, noFeed, optedOut } from '../../api'
import type { CatalogCompany, SourcesData } from '../../api'
import { plural } from '../../util'
import { useToast } from '../Feedback'
import Icon from '../Icon'
import { Skeleton } from '../ui'
import { Section } from './Section'

interface Props {
  data: SourcesData | null
  chosen: Set<string>
  setChosen: Dispatch<SetStateAction<Set<string>>>
}

/** `ids`, ticked or not, among the ones ticked before. */
const withThese = (ids: string[], on: boolean) => (before: Set<string>) => {
  const now = new Set(before)
  ids.forEach((id) => (on ? now.add(id) : now.delete(id)))
  return now
}

/** The built-in employers, by group, with a tick for each one a check reads. */
export function CompanyPicker({ data, chosen, setChosen }: Props) {
  const toast = useToast()
  const [filter, setFilter] = useState('')
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set(['big_tech', 'semis']))

  const companies = data?.companies ?? []
  const wanted = filter.trim().toLowerCase()
  const shown = companies.filter((c) => `${c.name} ${c.hubs.join(' ')}`.toLowerCase().includes(wanted))
  const toggle = (ids: string[], on: boolean) => setChosen(withThese(ids, on))
  const read = (c: CatalogCompany) => c.automatic && !noFeed(c)
  const autoCount = companies.filter((c) => chosen.has(c.id) && read(c)).length
  const portalCount = companies.filter((c) => chosen.has(c.id) && !read(c)).length

  // Employers added in the last 60 days that you haven't ticked: one button ticks them all (then Save).
  const newOnes = companies.filter((c) => c.new && read(c) && !chosen.has(c.id))
  return (
    <Section
      title={`Companies (${autoCount} read automatically${portalCount ? `, ${portalCount} to check yourself` : ''})`}
      hint="Careers sites of employers with engineering, data and embedded teams in India. Ticked companies are checked on every run. Ones marked “alerts” run their own portals and ones marked “no feed” have no public job feed, so check their careers pages or turn on their job alerts instead."
    >
      <div className="toolbar">
        <div className="input-icon">
          <Icon name="search" />
          <input placeholder="Find a company or city" value={filter} onChange={(e) => setFilter(e.target.value)} />
        </div>
        <button
          type="button"
          className="ghost small"
          onClick={() => setChosen(new Set(companies.filter((c) => c.default && c.automatic).map((c) => c.id)))}
        >
          Reset to recommended
        </button>
        {newOnes.length > 0 && (
          <button
            type="button"
            className="small"
            title={newOnes.map((c) => c.name).join(', ')}
            onClick={() => {
              toggle(newOnes.map((c) => c.id), true)
              toast.success(`Ticked ${newOnes.length} new employers. Press Save to keep them.`)
            }}
          >
            Tick {plural(newOnes.length, 'new employer')}
          </button>
        )}
      </div>
      {!data ? (
        <Skeleton rows={3} />
      ) : (
        data.groups.map((g) => {
          const cs = shown.filter((c) => c.group === g.id)
          if (cs.length === 0) return null
          const on = cs.filter((c) => chosen.has(c.id)).length
          const isOpen = openGroups.has(g.id) || !!wanted
          return (
            <div className="group" key={g.id}>
              <div className="group-head">
                <button type="button" className="link group-toggle" aria-expanded={isOpen} onClick={() => setOpenGroups(withThese([g.id], !openGroups.has(g.id)))}>
                  <span className={`chev ${isOpen ? 'open' : ''}`}>›</span> {g.name}
                </button>
                <span className="muted small-text">
                  {on}/{cs.length}
                </span>
                <span className="grow" />
                <button type="button" className="link small-text" onClick={() => toggle(cs.map((c) => c.id), true)}>
                  All
                </button>
                <button type="button" className="link small-text" onClick={() => toggle(cs.map((c) => c.id), false)}>
                  None
                </button>
              </div>
              {isOpen && (
                <div className="company-grid">
                  {cs.map((c) => (
                    <label key={c.id} className={`co-opt ${chosen.has(c.id) ? 'on' : ''}`} title={c.note || c.hubs.join(', ')}>
                      <input type="checkbox" checked={chosen.has(c.id)} onChange={(e) => toggle([c.id], e.target.checked)} />
                      <span className="grow">
                        <span className="co-name">{c.name}</span>
                        <span className="muted small-text">{c.hubs.join(', ')}</span>
                      </span>
                      <HowRead c={c} />
                    </label>
                  ))}
                </div>
              )}
            </div>
          )
        })
      )}
    </Section>
  )
}

/** How a company's openings reach you: the platform its site is read through, or why it isn't read. */
function HowRead({ c }: { c: CatalogCompany }) {
  if (!c.automatic) return <span className="tag k-follow_up">alerts</span>
  if (failing(c)) return <span className="tag st-error">failed</span>
  if (optedOut(c)) return <span className="tag" title="Its careers site asks automated tools not to read it">opted out</span>
  if (noFeed(c)) return <span className="tag k-follow_up" title="No public job feed was found: check its careers page or turn on its job alerts">no feed</span>
  const platform = c.sources[0]?.platform
  return <span className="tag">{platform === 'auto-detect' ? 'auto' : platform}</span>
}
