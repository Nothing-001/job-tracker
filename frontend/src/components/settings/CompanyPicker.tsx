import { useMemo, useState } from 'react'
import type { Dispatch, SetStateAction } from 'react'
import type { CatalogCompany, SourcesData } from '../../api'
import { useToast } from '../Feedback'
import Icon from '../Icon'
import { Skeleton } from '../ui'
import { Section } from './Section'

interface Props {
  data: SourcesData | null
  chosen: Set<string>
  setChosen: Dispatch<SetStateAction<Set<string>>>
}

// A company whose platform turned out to have no public feed is checked by hand, like one with its own portal.
const noFeed = (c: CatalogCompany) => c.sources.length > 0 && c.sources.every((s) => s.skipped === 'no_feed')

/** The built-in employers, by group, with a tick for each one a check reads. */
export function CompanyPicker({ data, chosen, setChosen }: Props) {
  const toast = useToast()
  const [filter, setFilter] = useState('')
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set(['big_tech', 'semis']))

  const byGroup = useMemo(() => {
    const f = filter.trim().toLowerCase()
    const out: Record<string, SourcesData['companies']> = {}
    for (const c of data?.companies ?? []) {
      if (f && !`${c.name} ${c.hubs.join(' ')}`.toLowerCase().includes(f)) continue
      ;(out[c.group] ??= []).push(c)
    }
    return out
  }, [data, filter])

  const toggle = (ids: string[], on: boolean) =>
    setChosen((prev) => {
      const next = new Set(prev)
      ids.forEach((id) => (on ? next.add(id) : next.delete(id)))
      return next
    })

  const autoCount = (data?.companies ?? []).filter((c) => chosen.has(c.id) && c.automatic && !noFeed(c)).length
  const portalCount = (data?.companies ?? []).filter((c) => chosen.has(c.id) && (!c.automatic || noFeed(c))).length

  // Employers added in the last 60 days that you haven't ticked: one button ticks them all (then Save).
  const newOnes = (data?.companies ?? []).filter((c) => c.new && c.automatic && !noFeed(c) && !chosen.has(c.id))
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
          onClick={() => setChosen(new Set((data?.companies ?? []).filter((c) => c.default && c.automatic).map((c) => c.id)))}
        >
          Reset to recommended
        </button>
        {newOnes.length > 0 && (
          <button
            type="button"
            className="small"
            title={newOnes.map((c) => c.name).join(', ')}
            onClick={() => {
              setChosen((prev) => new Set([...prev, ...newOnes.map((c) => c.id)]))
              toast.success(`Ticked ${newOnes.length} new employers. Press Save to keep them.`)
            }}
          >
            Tick {newOnes.length} new {newOnes.length === 1 ? 'employer' : 'employers'}
          </button>
        )}
      </div>
      {!data ? (
        <Skeleton rows={3} />
      ) : (
        data.groups
          .filter((g) => byGroup[g.id]?.length)
          .map((g) => {
            const cs = byGroup[g.id]
            const on = cs.filter((c) => chosen.has(c.id)).length
            const isOpen = openGroups.has(g.id) || !!filter.trim()
            return (
              <div className="group" key={g.id}>
                <div className="group-head">
                  <button
                    type="button"
                    className="link group-toggle"
                    aria-expanded={isOpen}
                    onClick={() =>
                      setOpenGroups((prev) => {
                        const next = new Set(prev)
                        if (next.has(g.id)) next.delete(g.id)
                        else next.add(g.id)
                        return next
                      })
                    }
                  >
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
                    {cs.map((c) => {
                      const failed = c.sources.some((s) => s.ok === false && !s.skipped)
                      const optedOut = c.sources.length > 0 && c.sources.every((s) => s.skipped === 'robots')
                      return (
                        <label key={c.id} className={`co-opt ${chosen.has(c.id) ? 'on' : ''}`} title={c.note || c.hubs.join(', ')}>
                          <input type="checkbox" checked={chosen.has(c.id)} onChange={(e) => toggle([c.id], e.target.checked)} />
                          <span className="grow">
                            <span className="co-name">{c.name}</span>
                            <span className="muted small-text">{c.hubs.join(', ')}</span>
                          </span>
                          {c.automatic ? (
                            failed ? (
                              <span className="tag st-error">failed</span>
                            ) : optedOut ? (
                              <span className="tag" title="Its careers site asks automated tools not to read it">opted out</span>
                            ) : noFeed(c) ? (
                              <span className="tag k-follow_up" title="No public job feed was found: check its careers page or turn on its job alerts">
                                no feed
                              </span>
                            ) : (
                              <span className="tag">{c.sources[0]?.platform === 'auto-detect' ? 'auto' : c.sources[0]?.platform}</span>
                            )
                          ) : (
                            <span className="tag k-follow_up">alerts</span>
                          )}
                        </label>
                      )
                    })}
                  </div>
                )}
              </div>
            )
          })
      )}
    </Section>
  )
}
