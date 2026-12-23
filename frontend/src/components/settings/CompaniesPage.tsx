import { useState } from 'react'
import { api } from '../../api'
import type { Preferences } from '../../api'
import { useLoad } from '../../hooks'
import { ListBox } from '../form'
import { CompanyPicker } from './CompanyPicker'
import { SaveBar } from './SaveBar'
import { Section } from './Section'
import { SourceChecker } from './SourceChecker'
import { NEXT_CHECK, useSaved } from './useSaved'

/** Whose careers sites are checked: the built-in employers, and any others. */
export function CompaniesPage({ saved, onSaved }: { saved: Preferences; onSaved: (p: Preferences) => void }) {
  const { data } = useLoad(api.jobSources)
  const { values: p, set, round, bar, onSubmit } = useSaved(saved, api.savePreferences, onSaved, NEXT_CHECK)
  const [added, setAdded] = useState(0) // links put in by the checker: the box starts again with them
  // Ticked again after unticking, a company is back in its old place, so nothing has changed.
  const choose = (now: Set<string>) => {
    const before = saved.companies.filter((id) => now.has(id))
    set({ companies: [...before, ...[...now].filter((id) => !saved.companies.includes(id))] })
  }
  const add = (link: string) => {
    set({ career_sites: [...p.career_sites, link] })
    setAdded((n) => n + 1)
  }
  return (
    <form className="settings-grid" onSubmit={onSubmit}>
      <CompanyPicker data={data} chosen={new Set(p.companies)} onChange={choose} />
      <Section title="Other careers sites" hint="A company that isn't in the list: paste a link to its careers page or to one of its jobs. One per line.">
        <ListBox key={`${round} ${added}`} label="Links or company names" rows={5} className="mono" value={p.career_sites}
          onChange={(career_sites) => set({ career_sites })} placeholder={'https://jobs.lever.co/somecompany\nrazorpay'} />
        <SourceChecker onAdd={add} />
      </Section>
      <SaveBar {...bar} />
    </form>
  )
}
