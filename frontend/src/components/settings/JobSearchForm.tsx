import { useState } from 'react'
import { api } from '../../api'
import type { Preferences } from '../../api'
import { useAction, useForm, useLoad } from '../../hooks'
import { AlertLinks } from '../discover/AlertEmails'
import { useToast } from '../Feedback'
import { Box, Check, Choice, FormEnd } from '../form'
import { CompanyPicker } from './CompanyPicker'
import { Section } from './Section'
import { SourceChecker } from './SourceChecker'

const LEVELS = [['intern', 'Internships'], ['fresher', 'Fresher / new grad'], ['junior', 'Junior (0–2 years)'], ['any', 'Any level']] as const

const listed = (text: string, between: RegExp | string = '\n') => text.split(between).map((x) => x.trim()).filter(Boolean)

/** The lists as you type them. */
const textOf = (p: Preferences) => ({
  roles: p.roles.join(', '),
  locations: p.locations.join(', '),
  exclude: p.exclude_keywords.join(', '),
  sites: p.career_sites.join('\n'),
  feeds: p.rss_feeds.join('\n'),
})

/** The settings that differ from the ones saved last. Only these are sent, so saving this form can't undo what another
 * page or device changed since it was opened: notifications, the ranking, a company ticked on the phone. */
const changed = (now: Preferences, saved: Preferences) =>
  Object.fromEntries(Object.entries(now).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(saved[k as keyof Preferences]))) as Partial<Preferences>

/** initial: the settings as last saved. */
export function JobSearchForm({ initial, onSaved }: { initial: Preferences; onSaved: (p: Preferences) => void }) {
  const toast = useToast()
  const { values: p, set: setP, field, tick } = useForm(initial)
  const { values: text, set: setText, field: box } = useForm(textOf(initial))
  const [chosen, setChosen] = useState<Set<string>>(new Set(initial.companies))
  const { data, reload } = useLoad(api.jobSources)
  const { submit, busy, error } = useAction('both') // the form is long, so also where you're looking

  const save = async () => {
    const now = {
      ...p,
      roles: listed(text.roles, /[,\n]/),
      locations: listed(text.locations, /[,\n]/),
      exclude_keywords: listed(text.exclude, /[,\n]/),
      career_sites: listed(text.sites),
      rss_feeds: listed(text.feeds),
      companies: [...chosen],
    }
    const saved = await api.savePreferences(changed(now, initial))
    onSaved(saved)
    setP(saved)
    setChosen(new Set(saved.companies))
    setText(textOf(saved))
    toast.success('Job search saved. Press Check now on Discover to use it straight away.')
    reload()
  }

  return (
    <form className="settings-grid" onSubmit={submit(save)}>
      <Section title="What you're looking for">
        <div className="form-grid">
          <Box label="Roles" wide {...box('roles')} placeholder="software engineer, machine learning engineer, embedded software engineer"
            hint="Comma-separated. Used as search terms and to rank matches." />
          <Box label="Locations" wide {...box('locations')} placeholder="Noida, Gurugram, Delhi, India"
            hint="To track every job in India, add “India”: jobs in your cities then rank first, and jobs elsewhere in India score 10 points lower but stay on Discover. Without “India”, only your cities are tracked. Delhi, Noida and Gurugram count as one area (NCR)." />
          <Choice label="Level" of={LEVELS} {...field('level')} />
          <Box label="Ignore postings older than (days)" type="number" min={1} max={365} {...field('max_age_days', Number)} />
          <Check {...tick('remote_ok')}>Include remote roles open to India</Check>
          <Check {...tick('hide_over_level')} disabled={p.level === 'any'}>Hide jobs that ask for 3 or more years of experience</Check>
          <Box label="Skip titles containing" wide {...box('exclude')} placeholder="sales, support"
            hint="Senior, lead, manager and VP titles, level 2+ titles (II, SDE-2, L2, Engineer 3) and titles asking for 2+ years are skipped for intern and fresher levels. Sales, marketing, finance, HR and other non-engineering titles are always skipped." />
        </div>
      </Section>

      <CompanyPicker data={data} chosen={chosen} setChosen={setChosen} />

      <Section
        title="Other careers sites"
        hint="Any company not in the list: paste the link of its careers page or of one of its job postings, one per line. Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable and Amazon links work; a plain company name is looked up automatically."
      >
        <textarea
          rows={5}
          className="mono"
          {...box('sites')}
          placeholder={'https://jobs.lever.co/somecompany\nhttps://acme.wd3.myworkdayjobs.com/en-US/careers\nrazorpay'}
        />
        <SourceChecker onAdd={(line) => setText({ sites: `${text.sites.trim()}\n${line}`.trim() })} />
      </Section>

      <Section title="Job boards & feeds">
        {(data?.boards ?? []).map((b) => (
          <label className="setting-row check" key={b.id} style={{ alignItems: 'flex-start' }}>
            <input type="checkbox" {...tick(`use_${b.id}`)} disabled={!b.configured} />
            <span className="grow">
              <span style={{ fontWeight: 600 }}>{b.name}</span>
              <span className="muted small-text" style={{ display: 'block' }}>
                {b.about} {!b.configured && b.key_from} {b.remote_only && 'Only used when remote roles are allowed.'}
              </span>
            </span>
          </label>
        ))}
        <label style={{ marginTop: 12 }}>
          RSS / Atom job feeds (one per line)
          <textarea rows={3} className="mono" {...box('feeds')} placeholder="https://example.com/jobs.rss" />
        </label>
      </Section>

      <Section
        title="Job-alert emails"
        hint="LinkedIn, Naukri, Indeed and Glassdoor can't be read automatically (their terms forbid it), but their alert emails can. Turn alerts on for your roles and cities on each site; with Gmail connected, every job in those emails shows up in Discover."
      >
        <AlertLinks alerts={data?.alerts ?? []} />
      </Section>

      <Section title="Scoring & schedule">
        <div className="form-grid">
          <Box label={<>Show matches scoring at least: <b>{p.min_score}</b></>} type="range" min={0} max={100} step={5} {...field('min_score', Number)} />
          <Box label="AI reviews per check (0 = off)" type="number" min={0} max={40} {...field('ai_per_run', Number)} />
          <Check className="span2" {...tick('auto_discover')}>Check for new openings automatically (every 12 hours while the backend runs)</Check>
        </div>
      </Section>

      <FormEnd busy={busy} error={error} save="Save job search" sticky />
    </form>
  )
}
