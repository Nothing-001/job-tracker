import { useState } from 'react'
import { api } from '../../api'
import type { SavedAnswer } from '../../api'
import { useAction } from '../../hooks'
import { useToast } from '../Feedback'
import Icon from '../Icon'

export function AnswersForm({ initial, onSaved }: { initial: SavedAnswer[]; onSaved: (items: SavedAnswer[]) => void }) {
  const toast = useToast()
  const [items, setItems] = useState<SavedAnswer[]>(initial.length ? initial : [{ question: '', answer: '' }])
  const { run, busy } = useAction()
  const update = (i: number, k: keyof SavedAnswer, v: string) => setItems((xs) => xs.map((x, j) => (j === i ? { ...x, [k]: v } : x)))
  const save = () =>
    run(async () => {
      const kept = await api.saveAnswers(items.filter((x) => x.question.trim() && x.answer.trim()))
      setItems(kept)
      onSaved(kept)
      toast.success('Answers saved')
    })
  return (
    <div className="card">
      <p className="muted" style={{ marginTop: 0 }}>
        Answers to questions that keep coming up ("Why do you want to join?", "Tell us about a project…"). When a form asks a
        similar question, autofill uses your answer. Answers you generate on an application's AI tab are used for that
        application too.
      </p>
      {items.map((a, i) => (
        <div className="answer-row" key={i}>
          <input value={a.question} placeholder="Question" onChange={(e) => update(i, 'question', e.target.value)} />
          <textarea rows={3} value={a.answer} placeholder="Your answer" onChange={(e) => update(i, 'answer', e.target.value)} />
          <button className="ghost danger small" onClick={() => setItems((xs) => xs.filter((_, j) => j !== i))} aria-label="Remove">
            <Icon name="trash" size={14} />
          </button>
        </div>
      ))}
      <div className="actions" style={{ marginTop: 12 }}>
        <button className="ghost" style={{ marginRight: 'auto' }} onClick={() => setItems((xs) => [...xs, { question: '', answer: '' }])}>
          <Icon name="plus" size={14} /> Add answer
        </button>
        <button className="primary" onClick={save} disabled={busy}>
          {busy ? 'Saving…' : 'Save answers'}
        </button>
      </div>
    </div>
  )
}
