import { useState } from 'react'
import type { AnswerDraft, AutofillResult, OpenQuestion } from '../../api'
import { useAction } from '../../hooks'
import Icon from '../Icon'
import { Options } from '../form'
import { Spinner } from '../ui'

interface Props {
  questions: OpenQuestion[]
  /** With what the AI has answered, and what came of the answers you approved. */
  now: AutofillResult
  /** The window is closed: an approved answer waits for the next time. */
  ended: boolean
  onApprove: (id: number, answer: string) => Promise<void>
  onAskAgain: () => Promise<void>
}

/** What the form still asks that the AI may answer. Its long answers go in by themselves; here is what waits for you, to read, change and
 * put in, and what it had no answer to. */
export function OpenQuestions({ questions, now, ended, onApprove, onAskAgain }: Props) {
  const { run, isBusy, busy } = useAction()
  const [answers, setAnswers] = useState<Record<number, string>>({}) // as you've changed them; what the window reports never touches these
  const [sent, setSent] = useState<number[]>([]) // approved, and on their way into the form
  const waiting = questions.filter((q) => ended || !q.coming) // the others are on their way into the form by themselves
  const drafts = Object.fromEntries(now.drafts.filter((d) => waiting.some((q) => q.id === d.id)).map((d) => [d.id, d]))
  const rest = questions.filter((q) => !drafts[q.id])
  const writing = rest.filter((q) => !ended && (q.coming || (now.busy && !now.tried.includes(q.id))))
  const stuck = rest.filter((q) => !writing.includes(q))
  const none = now.trouble ? [] : stuck.filter((q) => now.tried.includes(q.id))
  const unasked = stuck.filter((q) => !none.includes(q))

  const put = (id: number, answer: string) =>
    run(async () => {
      await onApprove(id, answer)
      setSent((s) => [...s, id])
    }, `put ${id}`)

  return (
    <div className="open-questions">
      {questions.map((q) => drafts[q.id] && (
        <Answer key={q.id} question={q} draft={drafts[q.id]} value={answers[q.id] ?? drafts[q.id].answer} problem={now.put_in[q.id] === 'in' ? '' : now.put_in[q.id]}
          ended={ended} sent={sent.includes(q.id) && !now.put_in[q.id]} busy={isBusy(`put ${q.id}`)} onChange={(v) => setAnswers((a) => ({ ...a, [q.id]: v }))}
          onPut={() => put(q.id, answers[q.id] ?? drafts[q.id].answer)} />
      ))}
      {writing.length > 0 && <div><Spinner label="The AI is writing answers. Long ones go into the form by themselves:" /><List of={writing} /></div>}
      {none.length > 0 && <div>Neither your resume nor your facts say an answer to:<List of={none} /></div>}
      {unasked.length > 0 && (
        <div>
          {now.trouble ? <div className="error">The AI couldn't answer: {now.trouble}</div> : 'The AI hasn’t been asked these:'}
          <List of={unasked} />
          {!ended && (
            <button className="small" onClick={() => run(onAskAgain, 'ask')} disabled={busy}>
              {isBusy('ask') ? <Spinner /> : <Icon name="sparkle" size={14} />} Let the AI try
            </button>
          )}
        </div>
      )}
    </div>
  )
}

const List = ({ of }: { of: OpenQuestion[] }) => <ul className="plain">{of.map((q) => <li key={q.id}>{q.question}</li>)}</ul>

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
          <textarea rows={5} value={value} onChange={says} />
        ) : (
          <input value={value} onChange={says} />
        )}
      </label>
      <span className="muted small-text">{draft.quote ? <>From your resume or facts: “{draft.quote}”</> : 'The company isn’t on your resume or in your facts.'}</span>
      {draft.unbacked.length > 0 && <div className="warn-box">Not on your resume or in your facts: {draft.unbacked.join(', ')}. Check it before you put it in.</div>}
      {draft.doubt && <div className="warn-box">On a second look: {draft.doubt}</div>}
      {draft.backup && <span className="small-text">A free backup wrote this, not Claude. Read it closely: they stretch a story now and then.</span>}
      {q.most > 0 && value.length > q.most && <div className="warn-box">The form takes {q.most} characters here, and this has {value.length}. Shorten it first.</div>}
      {problem && <div className="error">{problem}</div>}
      {sent ? (
        <span className="muted small-text">{ended ? 'Kept. It goes in when you press Fill application again.' : 'On its way into the form…'}</span>
      ) : (
        <button className="small primary" onClick={onPut} disabled={busy || !value.trim() || (q.most > 0 && value.length > q.most)}>
          {ended ? 'Keep for next time' : 'Put it in'}
        </button>
      )}
    </div>
  )
}
