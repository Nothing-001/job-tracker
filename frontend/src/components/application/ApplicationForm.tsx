import { ROLE_TYPES, SOURCES, STATUSES } from '../../api'
import type { ApplicationFields, Resume, Status } from '../../api'
import { idOrNull, orNull, useAction, useForm } from '../../hooks'
import { localIso } from '../../util'
import { Box, Choice, FormEnd } from '../form'

const EMPTY: ApplicationFields = {
  company: '',
  role: '',
  role_type: 'sde',
  location: null,
  source: null,
  job_url: null,
  status: 'applied',
  resume_version_id: null,
  applied_on: null,
  deadline: null,
  follow_up_on: null,
  notes: null,
  jd_text: null,
}

// Statuses that mean the application was sent, so it has an applied date.
const SENT: Status[] = ['applied', 'oa', 'interviewing', 'offer', 'rejected', 'ghosted']
const today = () => localIso(new Date()).slice(0, 10)

interface Props {
  initial?: Partial<ApplicationFields>
  resumes: Resume[]
  submitLabel: string
  onSubmit: (v: ApplicationFields) => Promise<void>
  onCancel: () => void
}

export default function ApplicationForm({ initial, resumes, submitLabel, onSubmit, onCancel }: Props) {
  const isNew = !initial
  // A new application starts with the newest base resume and, once sent, today's date, both shown so you can change
  // them. Nothing is filled in behind your back: a date you clear stays empty ("don't remember").
  const { values: v, set, field } = useForm<ApplicationFields>(() => {
    if (initial) return { ...EMPTY, ...initial }
    const newest = Math.max(0, ...resumes.filter((r) => r.parent_id === null).map((r) => r.id))
    return { ...EMPTY, applied_on: today(), resume_version_id: newest || null }
  })
  const { submit, busy, error } = useAction('inline')

  const setStatus = (status: Status) =>
    set({
      status,
      applied_on: !isNew ? v.applied_on : SENT.includes(status) ? (v.applied_on ?? today()) : status === 'wishlist' ? null : v.applied_on,
    })

  return (
    <form className="form-grid" onSubmit={submit(() => onSubmit(v))}>
      <Box label="Company *" {...field('company')} required autoFocus />
      <Box label="Role *" {...field('role')} required />
      <Choice label="Role type" of={ROLE_TYPES} {...field('role_type')} />
      <Choice label="Status" of={STATUSES} value={v.status} onChange={(e) => setStatus(e.target.value as Status)} />
      <Box label="Location" {...field('location', orNull)} placeholder="Noida, Gurgaon, Bangalore…" />
      <Choice label="Source / portal" of={SOURCES} none="—" {...field('source', orNull)} />
      <Choice label="Resume version" of={resumes.map((r) => [r.id, r.name])} none="—" {...field('resume_version_id', idOrNull)} />
      <Box label="Job URL" type="url" {...field('job_url', orNull)} placeholder="https://…" />
      <Box label="Applied on" type="date" {...field('applied_on', orNull)}
        hint={v.status !== 'wishlist' && (v.applied_on ? 'Change it if you applied on another day.' : "Leave empty if you don't remember.")} />
      <Box label="Deadline" type="date" {...field('deadline', orNull)} />
      <Box label="Follow up on" type="date" {...field('follow_up_on', orNull)} />
      <Box label="Notes" wide rows={3} {...field('notes', orNull)} placeholder="Referral contact, JD highlights, CTC…" />
      <Box label="Job description" wide rows={5} {...field('jd_text', orNull)}
        placeholder="Paste the full JD. The AI tools use it for tailoring, cover letters and prep." />
      <FormEnd busy={busy} error={error} save={submitLabel} onCancel={onCancel} />
    </form>
  )
}
