import { useEffect, useState } from 'react'
import { api, label } from '../api'
import type { Analytics, RateRow } from '../api'
import { EmptyState, PageHeader, Skeleton } from '../components/ui'

export default function AnalyticsPage() {
  const [a, setA] = useState<Analytics | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .analytics()
      .then(setA)
      .catch((e) => setError(e.message))
  }, [])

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
            <span><i className="sw cleared" /> Cleared</span>
            <span><i className="sw failed" /> Failed</span>
            <span><i className="sw pending" /> Pending</span>
          </div>
          {a.rounds_by_type.map((r) => (
            <div className="bar-row" key={r.round_type}>
              <span className="bar-label">{label(r.round_type)}</span>
              <div className="stack" style={{ width: `${(100 * (r.cleared + r.failed + r.pending)) / maxRound}%` }}>
                {r.cleared > 0 && <div className="seg cleared" style={{ flex: r.cleared }} title={`${r.cleared} cleared`} />}
                {r.failed > 0 && <div className="seg failed" style={{ flex: r.failed }} title={`${r.failed} failed`} />}
                {r.pending > 0 && <div className="seg pending" style={{ flex: r.pending }} title={`${r.pending} pending`} />}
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
            <th></th>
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
