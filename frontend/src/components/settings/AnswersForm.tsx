import { useState } from 'react'
import { api } from '../../api'
import type { SavedAnswer } from '../../api'
import Icon from '../Icon'
import { SaveBar } from './SaveBar'
import { useSaved } from './useSaved'

const BLANK: SavedAnswer = { question: '', answer: '' }
const filled = (items: SavedAnswer[]) => items.filter((x) => x.question.trim() && x.answer.trim())

export function AnswersForm({ saved, onSaved }: { saved: SavedAnswer[]; onSaved: (items: SavedAnswer[]) => void }) {
  const send = async ({ items = [] }: { items?: SavedAnswer[] }) => ({ items: await api.saveAnswers(items) })
  const { set, round, bar, onSubmit } = useSaved({ items: saved }, send, (now) => onSaved(now.items))
  return (
    <form className="settings-grid" onSubmit={onSubmit}>
      <Answers key={round} start={saved} onChange={(items) => set({ items: filled(items) })} />
      <SaveBar {...bar} />
    </form>
  )
}

/** The questions and answers as you edit them, unfinished ones included; those aren't saved. */
function Answers({ start, onChange }: { start: SavedAnswer[]; onChange: (items: SavedAnswer[]) => void }) {
  const [items, setItems] = useState(start.length ? start : [BLANK])
  const become = (now: SavedAnswer[]) => {
    setItems(now)
    onChange(now)
  }
  const update = (i: number, k: keyof SavedAnswer, v: string) => become(items.map((x, j) => (j === i ? { ...x, [k]: v } : x)))
  return (
    <div className="card">
      {items.map((a, i) => (
        <div className="answer-row" key={i}>
          <input value={a.question} placeholder="Question" onChange={(e) => update(i, 'question', e.target.value)} />
          <button type="button" className="ghost danger small" onClick={() => become(items.filter((_, j) => j !== i))} aria-label="Remove">
            <Icon name="trash" size={14} />
          </button>
          <textarea rows={2} value={a.answer} placeholder="Your answer" onChange={(e) => update(i, 'answer', e.target.value)} />
        </div>
      ))}
      <button type="button" className="ghost" style={{ marginTop: 12 }} onClick={() => become([...items, BLANK])}>
        <Icon name="plus" size={14} /> Add answer
      </button>
    </div>
  )
}
