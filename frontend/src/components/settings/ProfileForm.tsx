import { useState } from 'react'
import { api } from '../../api'
import type { Profile } from '../../api'
import { useAction } from '../../hooks'
import { useToast } from '../Feedback'
import Icon from '../Icon'

export function ProfileForm({ initial, onSaved }: { initial: Profile; onSaved: (p: Profile) => void }) {
  const toast = useToast()
  const [p, setP] = useState(initial)
  const { submit, busy } = useAction()
  const text = (k: keyof Profile, labelText: string, placeholder = '', type = 'text') => (
    <label>
      {labelText}
      <input type={type} value={(p[k] as string) ?? ''} placeholder={placeholder} onChange={(e) => setP({ ...p, [k]: e.target.value })} />
    </label>
  )
  const yesNo = (k: 'work_authorized' | 'needs_sponsorship' | 'willing_to_relocate', labelText: string) => (
    <label>
      {labelText}
      <select value={p[k] === null ? '' : p[k] ? 'yes' : 'no'} onChange={(e) => setP({ ...p, [k]: e.target.value === '' ? null : e.target.value === 'yes' })}>
        <option value="">Not set: leave it to me</option>
        <option value="yes">Yes</option>
        <option value="no">No</option>
      </select>
    </label>
  )
  const save = async () => {
    const kept = await api.saveProfile(p)
    setP(kept)
    onSaved(kept)
    toast.success('Profile saved')
  }
  return (
    <form className="card form-grid" onSubmit={submit(save)}>
      <p className="muted span2" style={{ margin: 0 }}>
        Used to fill application forms. Fields you leave empty are left for you to fill on the form.
      </p>
      <h3>You</h3>
      {text('first_name', 'First name')}
      {text('last_name', 'Last name')}
      {text('email', 'Email for applications', '', 'email')}
      {text('phone', 'Phone', '+91 …', 'tel')}
      {text('city', 'City', 'New Delhi')}
      {text('country', 'Country')}
      <h3>Links</h3>
      {text('linkedin_url', 'LinkedIn', 'https://linkedin.com/in/…', 'url')}
      {text('github_url', 'GitHub', 'https://github.com/…', 'url')}
      {text('portfolio_url', 'Portfolio / website', 'https://…', 'url')}
      <span />
      <h3>Education</h3>
      {text('college', 'College / university')}
      {text('degree', 'Degree', 'B.E.')}
      {text('major', 'Branch / major')}
      {text('graduation_year', 'Graduation year', '2027')}
      {text('cgpa', 'CGPA')}
      <span />
      <h3>Work & availability</h3>
      {text('current_company', 'Current company', 'Leave empty if none')}
      {text('current_title', 'Current title')}
      {text('experience_years', 'Years of experience', '0')}
      {text('notice_period', 'Notice period / earliest start', 'Immediate')}
      {text('current_ctc', 'Current CTC')}
      {text('expected_ctc', 'Expected CTC')}
      <h3>Yes / no questions</h3>
      {yesNo('work_authorized', 'Authorised to work in India?')}
      {yesNo('needs_sponsorship', 'Need visa sponsorship?')}
      {yesNo('willing_to_relocate', 'Willing to relocate?')}
      {text('how_heard', '"How did you hear about us?"', 'Company website')}
      <p className="muted small-text span2" style={{ margin: 0 }}>
        <Icon name="shield" size={13} /> Gender, ethnicity, disability, date of birth and ID-number questions are never filled
        automatically.
      </p>
      <div className="actions span2">
        <button className="primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save profile'}
        </button>
      </div>
    </form>
  )
}
