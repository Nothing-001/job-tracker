import { useState } from 'react'
import type { AnswerDraft, OpenQuestion } from '../../api'
import { useAction } from '../../hooks'
import { plural } from '../../util'
import Icon from '../Icon'
import { Options } from '../form'
import { Spinner } from '../ui'

interface Props {
  questions: OpenQuestion[]
  /** What came of the answers you approved, by the question's number: "in", or why it didn't go in. */
  putIn: Record<string, string>
  /** The window is closed: an approved answer waits for the next time. */
  ended: boolean
  onDraft: () => Promise<AnswerDraft[]>
  onApprove: (id: number, answer: string) => Promise<void>
}

/** What the form still asks that the AI can draft an answer to. You read each one, change it if you like, and put it in. */
export function OpenQuestions({ questions, putIn, ended, onDraft, onApprove }: Props) {
  const { run, isBusy, busy } = useAction()
  const [drafts, setDrafts] = useState<Record<number, AnswerDraft>>({})
  const [answers, setAnswers] = useState<Record<number, string>>({}) // as you've changed them; what the window reports never touches these
  const [asked, setAsked] = useState<number[]>([])
  const [sent, setSent] = useState<number[]>([]) // approved, and on their way into the form
  const undrafted = questions.filter((q) => !drafts[q.id])
  const fresh = undrafted.filter((q) => !asked.includes(q.id))

  const draft = () =>
    run(async () => {
      const got = await onDraft()
      setAsked((a) => [...a, ...questions.map((q) => q.id)])
      setDrafts((d) => ({ ...d, ...Object.fromEntries(got.filter((g) => !d[g.id]).map((g) => [g.id, g])) }))
    }, 'draft')
  const put = (id: number, answer: string) =>
    run(async () => {
      await onApprove(id, answer)
      setSent((s) => [...s, id])
    }, `put ${id}`)

  return (
    <div className="open-questions">
      {questions.map((q) => drafts[q.id] && (
        <Answer key={q.id} question={q} draft={drafts[q.id]} value={answers[q.id] ?? drafts[q.id].answer} problem={putIn[q.id] === 'in' ? '' : putIn[q.id]}
          ended={ended} sent={sent.includes(q.id) && !putIn[q.id]} busy={isBusy(`put ${q.id}`)} onChange={(v) => setAnswers((a) => ({ ...a, [q.id]: v }))}
          onPut={() => put(q.id, answers[q.id] ?? drafts[q.id].answer)} />
      ))}
      {undrafted.length > 0 && (
        <div>
          {fresh.length > 0 ? 'The AI can draft an answer, if your resume or your facts have one:' : 'Neither your resume nor your facts say an answer to:'}
          <ul className="plain">{undrafted.map((q) => <li key={q.id}>{q.question}</li>)}</ul>
        </div>
      )}
      {fresh.length > 0 && (
        <button className="small" onClick={draft} disabled={busy}>
          {isBusy('draft') ? <Spinner /> : <Icon name="sparkle" size={14} />} Draft {plural(fresh.length, 'answer')}
        </button>
      )}
    </div>
  )
}

interface AnswerProps {
  question: OpenQuestion
  draft: AnswerDraft
  value: string
  problem?: string
  ended: boolean
  sent: boolean
  busy: boolean
  onChange: (v: string) => void
  onPut: () => void
}

function Answer({ question: q, draft, value, problem, ended, sent, busy, onChange, onPut }: AnswerProps) {
  const says = (e: { target: { value: string } }) => onChange(e.target.value)
  return (
    <div className="open-question">
      <label>
        {q.question}
        {q.options.length > 0 ? (
          <select value={value} onChange={says}><Options of={q.options.map((o) => [o, o])} /></select>
        ) : q.long || value.length > 80 ? (
          <textarea rows={5} value={value} onChange={says} maxLength={q.most || undefined} />
        ) : (
          <input value={value} onChange={says} maxLength={q.most || undefined} />
        )}
      </label>
      <span className="muted small-text">{draft.quote ? <>From your resume or facts: “{draft.quote}”</> : 'The company isn’t on your resume or in your facts.'}</span>
      {draft.unbacked.length > 0 && <div className="warn-box">Not on your resume or in your facts: {draft.unbacked.join(', ')}. Check it before you put it in.</div>}
      {problem && <div className="error">{problem}</div>}
      {sent ? (
        <span className="muted small-text">{ended ? 'Kept. It goes in when you press Fill application again.' : 'On its way into the form…'}</span>
      ) : (
        <button className="small primary" onClick={onPut} disabled={busy || !value.trim()}>
          {ended ? 'Keep for next time' : 'Put it in'}
        </button>
      )}
    </div>
  )
}
