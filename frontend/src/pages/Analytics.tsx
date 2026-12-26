import { api, label } from '../api'
import type { RateRow } from '../api'
import { EmptyState, PageHeader, Skeleton } from '../components/ui'
import { useLoad } from '../hooks'
import { kept } from '../kept'

const numbers = kept('analytics', api.analytics)
const BARS = ['cleared', 'failed', 'pending'] as const // in the order the bars show them

export default function AnalyticsPage() {
  const { data: a, error } = useLoad(numbers(), 'inline')

  if (error) return <div className="error">{error}</div>
  if (!a) return <Skeleton rows={3} />
  if (a.funnel.applied === 0)
    return (
      <div className="narrow">
        <PageHeader title="Analytics" />
        <EmptyState icon="chart" title="Nothing to analyse yet">
          Analytics appear once you have applications past the wishlist stage: conversion at each step, which resumes and
          sources work best, and the topics you struggle with in interviews.
        </EmptyState>
      </div>
    )

  const f = a.funnel
  const steps = [
    { k: 'Applied', v: f.applied },
    { k: 'Shortlisted (OA+)', v: f.shortlisted },
    { k: 'Interviewed', v: f.interviewed },
    { k: 'Offers', v: f.offers },
  ]
  const maxRound = Math.max(1, ...a.rounds_by_type.map((r) => r.cleared + r.failed + r.pending))

  return (
    <div>
      <PageHeader title="Analytics" subtitle="How your applications convert, and where to focus your prep." />
      <div className="stats">
        {steps.map((s, i) => (
          <div className="card stat" key={s.k}>
            <div className="stat-v">{s.v}</div>
            <div className="muted">{s.k}</div>
            {i > 0 && steps[i - 1].v > 0 && (
              <div className="small-text muted">{Math.round((100 * s.v) / steps[i - 1].v)}% of previous</div>
            )}
          </div>
        ))}
      </div>

      <div className="analytics-grid">
        <section className="card">
          <h2>Where you lose: rounds by type</h2>
          {a.rounds_by_type.length === 0 && <p className="muted">Log interview rounds to see this.</p>}
          <div className="legend">
            {BARS.map((o) => (
              <span key={o}><i className={`sw ${o}`} /> {label(o)}</span>
            ))}
          </div>
          {a.rounds_by_type.map((r) => (
            <div className="bar-row" key={r.round_type}>
              <span className="bar-label">{label(r.round_type)}</span>
              <div className="stack" style={{ width: `${(100 * (r.cleared + r.failed + r.pending)) / maxRound}%` }}>
                {BARS.map((o) => r[o] > 0 && <div key={o} className={`seg ${o}`} style={{ flex: r[o] }} title={`${r[o]} ${o}`} />)}
              </div>
              <span className="bar-num">
                {r.cleared}/{r.cleared + r.failed}
              </span>
            </div>
          ))}
        </section>

        <section className="card">
          <h2>Topics that tripped you up</h2>
          {a.top_struggled_topics.length === 0 && (
            <p className="muted">Add “struggled with” tags to your rounds and the most frequent ones show up here.</p>
          )}
          <ul className="topic-list">
            {a.top_struggled_topics.map((t) => (
              <li key={t.topic}>
                <span className="topic">{t.topic}</span>
                <span className="muted">
                  {t.count}× {t.failed_count > 0 && <b className="fail-text">· {t.failed_count} in failed rounds</b>}
                </span>
              </li>
            ))}
          </ul>
        </section>

        <RateTable title="Shortlist rate by resume version" rows={a.by_resume} />
        <RateTable title="Shortlist rate by role type" rows={a.by_role_type} fmt={label} />
        <RateTable title="Shortlist rate by source" rows={a.by_source} fmt={label} />
      </div>
    </div>
  )
}

function RateTable({ title, rows, fmt = (k) => k }: { title: string; rows: RateRow[]; fmt?: (k: string) => string }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      <table className="rates">
        <thead>
          <tr>
            <th />
            <th>Applied</th>
            <th>Shortlisted</th>
            <th>Offers</th>
            <th className="rate-col">Rate</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <td>{fmt(r.key)}</td>
              <td>{r.applied}</td>
              <td>{r.shortlisted}</td>
              <td>{r.offers}</td>
              <td className="rate-col">
                <div className="rate">
                  <div className="rate-fill" style={{ width: `${r.shortlist_rate * 100}%` }} />
                  <span>{Math.round(r.shortlist_rate * 100)}%</span>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
