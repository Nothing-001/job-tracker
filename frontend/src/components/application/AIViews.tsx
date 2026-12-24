import type { ReactNode } from 'react'
import { label } from '../../api'
import type { PrepOutput, Resume, ResumeReview, TailorOutput } from '../../api'
import { fileName, hasPdf, plural, resumeExt } from '../../util'
import { CopyButton, DownloadButton, PdfButton } from '../CopyButton'

export function Score({ value, caption }: { value: number; caption?: string }) {
  const tone = value >= 75 ? 'good' : value >= 55 ? 'mid' : 'bad'
  return (
    <div className={`score ${tone}`}>
      <span className="score-v">{value}</span>
      {caption && <span className="muted small-text">{caption}</span>}
    </div>
  )
}

export function ReviewView({ r }: { r: ResumeReview }) {
  const order = { high: 0, medium: 1, low: 2 }
  return (
    <div className="ai-out">
      <div className="row">
        <Score value={r.overall_score} caption="shortlist odds" />
        <p className="grow">{r.summary}</p>
      </div>
      <List title="What to fix" kind="issues" of={[...r.issues].sort((a, b) => order[a.severity] - order[b.severity])}>
        {(i) => (
          <Ranked by={i.severity}>
            <div>
              <b>{i.section}:</b> {i.problem}
            </div>
            <div className="muted">→ {i.fix}</div>
          </Ranked>
        )}
      </List>
      {r.bullet_rewrites.length > 0 && <h3>Bullet rewrites</h3>}
      {r.bullet_rewrites.map((b, k) => (
        <div className="rewrite" key={k}>
          <div className="before">{b.original}</div>
          <div className="after">
            {b.rewritten} <CopyButton text={b.rewritten} />
          </div>
          <div className="muted small-text">{b.why}</div>
        </div>
      ))}
      <List title="Strengths" of={r.strengths} />
      <List title="Missing sections" of={r.missing_sections} />
      <List title="ATS / formatting" of={r.ats_notes} />
    </div>
  )
}

/** version: the resume it became, unless you've deleted that. */
export function TailorView({ o, company, version }: { o: TailorOutput; company: string; version?: Resume }) {
  return (
    <div className="ai-out">
      <div className="row">
        <Score value={o.match_score_before} caption="match before" />
        <span className="arrow">→</span>
        <Score value={o.match_score_after} caption="match after" />
      </div>
      <List title="Changes" of={o.changes}>
        {(c) => <><b>{c.section}:</b> {c.change} <span className="muted">— {c.reason}</span></>}
      </List>
      {o.placeholders.length > 0 && (
        <div className="warn-box">
          Fill in these placeholders with real numbers before sending: {o.placeholders.join(', ')}
        </div>
      )}
      {!!o.unbacked?.length && (
        <div className="warn-box">
          Not on your resume or in your facts: {o.unbacked.join(', ')}. Take them out, or add them to your facts if they're true.
        </div>
      )}
      <Cut of={o.cut} />
      <Chips title="Matched keywords" items={o.matched_keywords} />
      <Chips title="Missing (not on your resume)" items={o.missing_keywords} bad />
      <List title="Gaps to cover in prep or cover letter" of={o.gaps} />
      <div className="section-head">
        <h3>Tailored resume</h3>
        <div className="head-actions">
          {version && hasPdf(version) && <PdfButton of={version} />}
          <CopyButton text={o.tailored_resume} />
          <DownloadButton label="Text" text={o.tailored_resume} filename={`resume-${fileName(company.toLowerCase())}.${resumeExt(o.tailored_resume)}`} />
        </div>
      </div>
      <pre className="code">{o.tailored_resume}</pre>
    </div>
  )
}

/** What a free backup had written about you that your resume and facts don't say (services/claims.py). null: nobody could check. */
export function Cut({ of }: { of?: string[] | null }) {
  if (of === null)
    return <div className="warn-box">A free AI wrote this, and it couldn't be checked against your facts. Look for things you never said before you send it.</div>
  if (!of?.length) return null
  return (
    <details className="small-text">
      <summary className="muted">Taken out again: {plural(of.length, 'claim')} your resume and facts don't make</summary>
      <List title="If one is true, add it in Settings → Facts for the AI" of={of} />
    </details>
  )
}

export function PrepView({ o }: { o: PrepOutput }) {
  return (
    <div className="ai-out">
      <h3>Your 60-second pitch</h3>
      <p className="pitch">
        {o.pitch} <CopyButton text={o.pitch} />
      </p>
      <Cut of={o.cut} />
      <List title="Revise first" kind="issues" of={o.focus_topics}>
        {(t) => <Ranked by={t.priority}><b>{t.topic}</b> <span className="muted">— {t.why}</span></Ranked>}
      </List>
      <List title="Likely questions" of={o.likely_questions}>
        {(q) => <><span className="tag">{label(q.round_type)}</span> {q.question}<div className="muted small-text">{q.what_they_look_for}</div></>}
      </List>
      <List title="Project deep-dive" of={o.project_deep_dive}>
        {(q) => <><b>{q.project}:</b> {q.question}<div className="muted small-text">Hint: {q.answer_hint}</div></>}
      </List>
      <List title="Behavioral" of={o.behavioral}>
        {(q) => <>{q.question}<div className="muted small-text">Use: {q.story_hint}</div></>}
      </List>
      <List title="Ask them" of={o.questions_to_ask} />
    </div>
  )
}

/** A heading and what's under it, when there's anything. Texts are shown as they are; for anything else, say how. */
function List<T>({ title, of, kind = 'plain', children }: { title: string; of: T[]; kind?: string; children?: (x: T) => ReactNode }) {
  if (!of.length) return null
  return (
    <>
      <h3>{title}</h3>
      <ul className={kind}>
        {of.map((x, k) => (
          <li key={k}>{children ? children(x) : String(x)}</li>
        ))}
      </ul>
    </>
  )
}

/** Something with how much it matters beside it. */
function Ranked({ by, children }: { by: 'high' | 'medium' | 'low'; children: ReactNode }) {
  return (
    <>
      <span className={`sev ${by}`}>{by}</span>
      <div>{children}</div>
    </>
  )
}

function Chips({ title, items, bad }: { title: string; items: string[]; bad?: boolean }) {
  if (!items.length) return null
  return (
    <>
      <h3>{title}</h3>
      <div className="topics">
        {items.map((x) => (
          <span key={x} className={`topic ${bad ? 'bad' : ''}`}>
            {x}
          </span>
        ))}
      </div>
    </>
  )
}
