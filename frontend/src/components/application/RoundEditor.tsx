import { useState } from 'react'
import { OUTCOMES, ROUND_TYPES } from '../../api'
import type { Round, RoundFields } from '../../api'
import { orNull, useAction, useForm } from '../../hooks'
import { Box, Choice, FormEnd } from '../form'

const BLANK: RoundFields = {
  round_type: 'dsa', title: null, scheduled_at: null, outcome: 'pending', struggled_topics: [], questions: null, notes: null,
}

interface Props {
  initial?: Round
  onSave: (d: RoundFields) => Promise<void>
  onCancel: () => void
  onDelete?: () => void
}

export default function RoundEditor({ initial, onSave, onCancel, onDelete }: Props) {
  const { values, field } = useForm<RoundFields>(initial ?? BLANK)
  const [topics, setTopics] = useState(values.struggled_topics.join(', '))
  const { submit, busy, error } = useAction('inline')
  const save = () => onSave({ ...values, struggled_topics: topics.split(',').map((t) => t.trim()).filter(Boolean) })
  const when = field('scheduled_at', orNull)

  return (
    <form className="form-grid round-editor" onSubmit={submit(save)}>
      <Choice label="Round type" of={ROUND_TYPES} {...field('round_type')} />
      <Box label="Title" {...field('title', orNull)} placeholder="Technical round 2" />
      <Box label="Scheduled" type="datetime-local" {...when} value={String(when.value).slice(0, 16)} />
      <Choice label="Outcome" of={OUTCOMES} {...field('outcome')} />
      <Box label="Struggled with (comma-separated)" wide value={topics} onChange={(e) => setTopics(e.target.value)}
        placeholder="dp, os paging, star story on conflict" />
      <Box label="Questions asked" wide rows={3} {...field('questions', orNull)} />
      <Box label="Notes" wide rows={2} {...field('notes', orNull)} />
      <FormEnd busy={busy} error={error} save={initial ? 'Save' : 'Add round'} onCancel={onCancel}>
        {onDelete && (
          <button type="button" className="danger ghost" onClick={onDelete} style={{ marginRight: 'auto' }}>
            Delete round
          </button>
        )}
      </FormEnd>
    </form>
  )
}
