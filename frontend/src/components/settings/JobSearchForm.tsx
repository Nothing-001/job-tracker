import { useState } from 'react'
import { api } from '../../api'
import type { Preferences } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { ExternalLink } from '../ExternalLink'
import { useToast } from '../Feedback'
import Icon from '../Icon'
import { CompanyPicker } from './CompanyPicker'
import { Section } from './Section'
import { SourceChecker } from './SourceChecker'

const splitList = (s: string) =>
  s
    .split(/[,\n]/)
    .map((x) => x.trim())
    .filter(Boolean)
const lines = (s: string) =>
  s
    .split('\n')
    .map((x) => x.trim())
    .filter(Boolean)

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
  const [p, setP] = useState(initial)
  const [text, setText] = useState(textOf(initial))
  const [chosen, setChosen] = useState<Set<string>>(new Set(initial.companies))
  const { data, reload } = useLoad(api.jobSources)
  const { submit, busy, error } = useAction('both') // the form is long, so also where you're looking

  const save = async () => {
    const now = {
      ...p,
      roles: splitList(text.roles),
      locations: splitList(text.locations),
      exclude_keywords: splitList(text.exclude),
      career_sites: lines(text.sites),
      rss_feeds: lines(text.feeds),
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
          <label className="span2">
            Roles
            <input value={text.roles} onChange={(e) => setText({ ...text, roles: e.target.value })} placeholder="software engineer, machine learning engineer, embedded software engineer" />
            <span className="hint-text">Comma-separated. Used as search terms and to rank matches.</span>
          </label>
          <label className="span2">
            Locations
            <input value={text.locations} onChange={(e) => setText({ ...text, locations: e.target.value })} placeholder="Noida, Gurugram, Delhi, India" />
            <span className="hint-text">To track every job in India, add “India”: jobs in your cities then rank first, and jobs elsewhere in India score 10 points lower but stay on Discover. Without “India”, only your cities are tracked. Delhi, Noida and Gurugram count as one area (NCR).</span>
          </label>
          <label>
            Level
            <select value={p.level} onChange={(e) => setP({ ...p, level: e.target.value as Preferences['level'] })}>
              <option value="intern">Internships</option>
              <option value="fresher">Fresher / new grad</option>
              <option value="junior">Junior (0–2 years)</option>
              <option value="any">Any level</option>
            </select>
          </label>
          <label>
            Ignore postings older than (days)
            <input type="number" min={1} max={365} value={p.max_age_days} onChange={(e) => setP({ ...p, max_age_days: Number(e.target.value) })} />
          </label>
          <label className="check">
            <input type="checkbox" checked={p.remote_ok} onChange={(e) => setP({ ...p, remote_ok: e.target.checked })} /> Include remote roles open to India
          </label>
          <span />
          <label className="span2">
            Skip titles containing
            <input value={text.exclude} onChange={(e) => setText({ ...text, exclude: e.target.value })} placeholder="sales, support" />
            <span className="hint-text">
              Senior, lead, manager and VP titles, level 2+ titles (II, SDE-2, L2, Engineer 3) and titles asking for 2+ years are skipped
              for intern and fresher levels. Sales, marketing, finance, HR and other non-engineering titles are always skipped.
            </span>
          </label>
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
          value={text.sites}
          onChange={(e) => setText({ ...text, sites: e.target.value })}
          placeholder={'https://jobs.lever.co/somecompany\nhttps://acme.wd3.myworkdayjobs.com/en-US/careers\nrazorpay'}
        />
        <SourceChecker onAdd={(line) => setText((t) => ({ ...t, sites: t.sites.trim() ? `${t.sites.trim()}\n${line}` : line }))} />
      </Section>

      <Section title="Job boards & feeds">
        {(data?.boards ?? []).map((b) => (
          <label className="setting-row check" key={b.id} style={{ alignItems: 'flex-start' }}>
            <input
              type="checkbox"
              checked={p[`use_${b.id}`]}
              disabled={!b.configured}
              onChange={(e) => setP({ ...p, [`use_${b.id}`]: e.target.checked })}
            />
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
          <textarea rows={3} className="mono" value={text.feeds} onChange={(e) => setText({ ...text, feeds: e.target.value })} placeholder="https://example.com/jobs.rss" />
        </label>
      </Section>

      <Section
        title="Job-alert emails"
        hint="LinkedIn, Naukri, Indeed and Glassdoor can't be read automatically (their terms forbid it), but their alert emails can. Turn alerts on for your roles and cities on each site; with Gmail connected, every job in those emails shows up in Discover."
      >
        <div className="chips">
          {(data?.alerts ?? [])
            .filter((a) => a.setup_url)
            .map((a) => (
              <ExternalLink key={a.id} className="filter" href={a.setup_url}>
                {a.name} <Icon name="external" size={12} />
              </ExternalLink>
            ))}
        </div>
      </Section>

      <Section title="Scoring & schedule">
        <div className="form-grid">
          <label>
            Show matches scoring at least: <b>{p.min_score}</b>
            <input type="range" min={0} max={100} step={5} value={p.min_score} onChange={(e) => setP({ ...p, min_score: Number(e.target.value) })} />
          </label>
          <label>
            AI reviews per check (0 = off)
            <input type="number" min={0} max={40} value={p.ai_per_run} onChange={(e) => setP({ ...p, ai_per_run: Number(e.target.value) })} />
          </label>
          <label className="check span2">
            <input type="checkbox" checked={p.auto_discover} onChange={(e) => setP({ ...p, auto_discover: e.target.checked })} /> Check for new
            openings automatically (every 12 hours while the backend runs)
          </label>
        </div>
      </Section>

      {error && <div className="error">{error}</div>}
      <div className="actions sticky-actions">
        <button className="primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save job search'}
        </button>
      </div>
    </form>
  )
}
