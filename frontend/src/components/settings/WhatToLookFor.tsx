import { api } from '../../api'
import type { Preferences } from '../../api'
import { Box, Choice, ListBox, Switch } from '../form'
import { SaveBar } from './SaveBar'
import { Section } from './Section'
import { NEXT_CHECK, useSaved } from './useSaved'

const LEVELS = [['intern', 'Internships'], ['fresher', 'Fresher / new grad'], ['junior', 'Junior (0–2 years)'], ['any', 'Any level']] as const

/** The jobs you want, the ones you don't, and how the rest are checked. */
export function WhatToLookFor({ saved, onSaved }: { saved: Preferences; onSaved: (p: Preferences) => void }) {
  const { values: p, set, field, tick, round, bar, onSubmit } = useSaved(saved, api.savePreferences, onSaved, NEXT_CHECK)
  const list = (name: 'roles' | 'locations' | 'exclude_keywords') => ({ value: p[name], onChange: (v: string[]) => set({ [name]: v }) })
  return (
    <form className="settings-grid" onSubmit={onSubmit}>
      <Section title="The jobs you want">
        <div className="form-grid" key={round}>
          <ListBox label="Roles" wide {...list('roles')} placeholder="software engineer, data scientist" hint="Separate them with commas." />
          <ListBox label="Locations" wide {...list('locations')} placeholder="Noida, Gurugram, Delhi, India"
            hint="Add “India” to see jobs in the whole country. Your cities still come first." />
          <Choice label="Level" of={LEVELS} {...field('level')} />
        </div>
        <Switch {...tick('remote_ok')}>Include remote jobs open to India</Switch>
      </Section>

      <Section title="What to leave out">
        <Switch {...tick('hide_internships')} disabled={p.level === 'intern'}
          hint={p.level === 'intern' ? 'Your level is Internships, so they stay.' : 'Jobs that call themselves one, in the title or the text. Other trainee and apprentice jobs stay.'}>
          Hide internships
        </Switch>
        <Switch {...tick('hide_over_level')} disabled={p.level === 'any'} hint="Read from each job's description.">
          Hide jobs that ask for 3 or more years of experience
        </Switch>
        <div className="form-grid" key={round} style={{ marginTop: 14 }}>
          <Box label="Hide jobs older than (days)" type="number" min={1} max={365} {...field('max_age_days', Number)}
            hint="Jobs that the company's own site still has stay, however old they are." />
          <ListBox label="Hide jobs with these words in the title" {...list('exclude_keywords')} placeholder="sales, support" />
        </div>
        <p className="hint-text">Jobs outside engineering are always left out, and so are senior jobs unless your level is Any.</p>
      </Section>

      <Section title="Matches and checks">
        <div className="form-grid">
          <Box label={<>Show matches scoring at least: <b>{p.min_score}</b></>} type="range" min={0} max={100} step={5} {...field('min_score', Number)} />
          <Box label="Jobs the AI reviews at each check (0 to 40)" type="number" min={0} max={40} {...field('ai_per_run', Number)} />
          <Box label="Lowest pay you'd accept (lakhs a year)" type="number" min={0} max={200} step="any" {...field('least_pay', Number)}
            hint="A job whose posting states less scores 10 at most. Estimates and job sites' own figures never count. 0 means any pay." />
          <Box label="Min pay slider starts at (lakhs a year)" type="number" min={0} max={30} {...field('min_pay', Number)}
            hint="Discover leaves out jobs that pay less, by estimates too, until you move the slider. 0 means any pay." />
        </div>
        <Switch {...tick('auto_discover')} hint="While the laptop is on.">Check for new jobs every 12 hours</Switch>
      </Section>
      <SaveBar {...bar} />
    </form>
  )
}
