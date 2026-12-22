import type { ReactNode } from 'react'

/** One card of the job search form. */
export function Section({ title, children, hint }: { title: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      <h2 style={{ marginBottom: hint ? 4 : 12 }}>{title}</h2>
      {hint && <p className="muted" style={{ marginTop: 0 }}>{hint}</p>}
      {children}
    </section>
  )
}
