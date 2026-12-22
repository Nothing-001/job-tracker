import { label } from '../../api'
import type { PrepOutput, ResumeReview, TailorOutput } from '../../api'
import { resumeExt } from '../../util'
import { CopyButton, DownloadButton } from '../CopyButton'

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
  const issues = [...r.issues].sort((a, b) => order[a.severity] - order[b.severity])
  return (
    <div className="ai-out">
      <div className="row">
        <Score value={r.overall_score} caption="shortlist odds" />
        <p className="grow">{r.summary}</p>
      </div>
      {issues.length > 0 && (
        <>
          <h3>What to fix</h3>
          <ul className="issues">
            {issues.map((i, k) => (
              <li key={k}>
                <span className={`sev ${i.severity}`}>{i.severity}</span>
                <div>
                  <div>
                    <b>{i.section}:</b> {i.problem}
                  </div>
                  <div className="muted">→ {i.fix}</div>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {r.bullet_rewrites.length > 0 && (
        <>
          <h3>Bullet rewrites</h3>
          {r.bullet_rewrites.map((b, k) => (
            <div className="rewrite" key={k}>
              <div className="before">{b.original}</div>
              <div className="after">
                {b.rewritten} <CopyButton text={b.rewritten} />
              </div>
              <div className="muted small-text">{b.why}</div>
            </div>
          ))}
        </>
      )}
      <ListBlock title="Strengths" items={r.strengths} />
      <ListBlock title="Missing sections" items={r.missing_sections} />
      <ListBlock title="ATS / formatting" items={r.ats_notes} />
    </div>
  )
}

export function TailorView({ o, company }: { o: TailorOutput; company: string }) {
  return (
    <div className="ai-out">
      <div className="row">
        <Score value={o.match_score_before} caption="match before" />
        <span className="arrow">→</span>
        <Score value={o.match_score_after} caption="match after" />
      </div>
      <h3>Changes</h3>
      <ul className="plain">
        {o.changes.map((c, k) => (
          <li key={k}>
            <b>{c.section}:</b> {c.change} <span className="muted">— {c.reason}</span>
          </li>
        ))}
      </ul>
      {o.placeholders.length > 0 && (
        <div className="warn-box">
          Fill in these placeholders with real numbers before sending: {o.placeholders.join(', ')}
        </div>
      )}
      <Chips title="Matched keywords" items={o.matched_keywords} />
      <Chips title="Missing (not on your resume)" items={o.missing_keywords} bad />
      <ListBlock title="Gaps to cover in prep or cover letter" items={o.gaps} />
      <div className="section-head">
        <h3>Tailored resume</h3>
        <div className="head-actions">
          <CopyButton text={o.tailored_resume} />
          <DownloadButton
            text={o.tailored_resume}
            filename={`resume-${company.toLowerCase().replace(/\W+/g, '-')}.${resumeExt(o.tailored_resume)}`}
          />
        </div>
      </div>
      <pre className="code">{o.tailored_resume}</pre>
    </div>
  )
}

export function PrepView({ o }: { o: PrepOutput }) {
  return (
    <div className="ai-out">
      <h3>Your 60-second pitch</h3>
      <p className="pitch">
        {o.pitch} <CopyButton text={o.pitch} />
      </p>
      <h3>Revise first</h3>
      <ul className="issues">
        {o.focus_topics.map((t, k) => (
          <li key={k}>
            <span className={`sev ${t.priority}`}>{t.priority}</span>
            <div>
              <b>{t.topic}</b> <span className="muted">— {t.why}</span>
            </div>
          </li>
        ))}
      </ul>
      <h3>Likely questions</h3>
      <ul className="plain">
        {o.likely_questions.map((q, k) => (
          <li key={k}>
            <span className="tag">{label(q.round_type)}</span> {q.question}
            <div className="muted small-text">{q.what_they_look_for}</div>
          </li>
        ))}
      </ul>
      <h3>Project deep-dive</h3>
      <ul className="plain">
        {o.project_deep_dive.map((q, k) => (
          <li key={k}>
            <b>{q.project}:</b> {q.question}
            <div className="muted small-text">Hint: {q.answer_hint}</div>
          </li>
        ))}
      </ul>
      <h3>Behavioral</h3>
      <ul className="plain">
        {o.behavioral.map((q, k) => (
          <li key={k}>
            {q.question}
            <div className="muted small-text">Use: {q.story_hint}</div>
          </li>
        ))}
      </ul>
      <ListBlock title="Ask them" items={o.questions_to_ask} />
    </div>
  )
}

function ListBlock({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <>
      <h3>{title}</h3>
      <ul className="plain">
        {items.map((x, k) => (
          <li key={k}>{x}</li>
        ))}
      </ul>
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
