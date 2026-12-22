import { useEffect, useMemo, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { api } from '../api'
import type { CatalogCompany, Preferences, SourceCheck, SourcesData } from '../api'
import { useToast } from './Feedback'
import Icon from './Icon'
import { Skeleton, Spinner } from './ui'
import { ExternalLink } from './ExternalLink'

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

/** The settings that differ from the ones saved last. Only these are sent, so saving this form can't undo what another
 * page or device changed since it was opened: notifications, the ranking, a company ticked on the phone. */
const changed = (now: Preferences, saved: Preferences) =>
  Object.fromEntries(Object.entries(now).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(saved[k as keyof Preferences]))) as Partial<Preferences>

function Section({ title, children, hint }: { title: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      <h2 style={{ marginBottom: hint ? 4 : 12 }}>{title}</h2>
      {hint && <p className="muted" style={{ marginTop: 0 }}>{hint}</p>}
      {children}
    </section>
  )
}

/** initial: the settings as last saved. */
export default function JobSearchSettings({ initial, onSaved }: { initial: Preferences; onSaved: (p: Preferences) => void }) {
  const toast = useToast()
  const [p, setP] = useState(initial)
  const [text, setText] = useState({
    roles: initial.roles.join(', '),
    locations: initial.locations.join(', '),
    exclude: initial.exclude_keywords.join(', '),
    sites: initial.career_sites.join('\n'),
    feeds: initial.rss_feeds.join('\n'),
  })
  const [chosen, setChosen] = useState<Set<string>>(new Set(initial.companies))
  const [data, setData] = useState<SourcesData | null>(null)
  const [filter, setFilter] = useState('')
  const [openGroups, setOpenGroups] = useState<Set<string>>(new Set(['big_tech', 'semis']))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api.jobSources().then(setData).catch((e) => toast.error(e.message))
  }, [toast])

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

  const save = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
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
      setText({
        roles: saved.roles.join(', '),
        locations: saved.locations.join(', '),
        exclude: saved.exclude_keywords.join(', '),
        sites: saved.career_sites.join('\n'),
        feeds: saved.rss_feeds.join('\n'),
      })
      toast.success('Job search saved. Press Check now on Discover to use it straight away.')
      api.jobSources().then(setData).catch(() => {})
    } catch (err) {
      setError((err as Error).message)
      toast.error((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // A company whose platform turned out to have no public feed is checked by hand, like one with its own portal.
  const noFeed = (c: CatalogCompany) => c.sources.length > 0 && c.sources.every((s) => s.skipped === 'no_feed')
  const autoCount = (data?.companies ?? []).filter((c) => chosen.has(c.id) && c.automatic && !noFeed(c)).length
  // Employers added in the last 60 days that you haven't ticked: one button ticks them all (then Save).
  const newOnes = (data?.companies ?? []).filter((c) => c.new && c.automatic && !noFeed(c) && !chosen.has(c.id))
  const portalCount = (data?.companies ?? []).filter((c) => chosen.has(c.id) && (!c.automatic || noFeed(c))).length

  return (
    <form className="settings-grid" onSubmit={save}>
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

function SourceChecker({ onAdd }: { onAdd: (line: string) => void }) {
  const [value, setValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<SourceCheck | null>(null)
  const [error, setError] = useState<string | null>(null)
  const check = async () => {
    if (!value.trim()) return
    setBusy(true)
    setError(null)
    setResult(null)
    try {
      setResult(await api.checkSource(value.trim()))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="checker">
      <div className="row">
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              check()
            }
          }}
          placeholder="Try a link or company name before adding it"
        />
        <button type="button" onClick={check} disabled={busy || !value.trim()}>
          {busy ? <Spinner /> : <Icon name="search" size={14} />} Check
        </button>
      </div>
      {error && <div className="error" style={{ marginTop: 8 }}>{error}</div>}
      {result && (
        <div className="info-box" style={{ marginTop: 8 }}>
          <b>{result.company ?? 'This board'}</b> on {result.platform}: {result.fetched} openings listed, {result.in_india} in India.
          {result.sample.length > 0 && (
            <ul className="plain" style={{ margin: '6px 0' }}>
              {result.sample.map((s, i) => (
                <li key={i}>
                  {s.title}
                  {s.location ? ` · ${s.location}` : ''}
                </li>
              ))}
            </ul>
          )}
          <button
            type="button"
            className="small primary"
            onClick={() => {
              onAdd(result.resolved ?? result.token)
              setResult(null)
              setValue('')
            }}
          >
            <Icon name="plus" size={14} /> Add to my list
          </button>
        </div>
      )}
    </div>
  )
}
