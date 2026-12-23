import { api } from '../../api'
import type { Profile } from '../../api'
import { useAction, useForm } from '../../hooks'
import { useToast } from '../Feedback'
import { Box, Choice, FormEnd } from '../form'
import Icon from '../Icon'

const YES_NO = [['yes', 'Yes'], ['no', 'No']] as const

export function ProfileForm({ initial, onSaved }: { initial: Profile; onSaved: (p: Profile) => void }) {
  const toast = useToast()
  const { values: p, set, field } = useForm(initial)
  const { submit, busy } = useAction()
  const text = (k: keyof Profile, label: string, placeholder = '', type = 'text') => <Box label={label} type={type} {...field(k)} placeholder={placeholder} />
  const yesNo = (k: 'work_authorized' | 'needs_sponsorship' | 'willing_to_relocate', label: string) => (
    <Choice label={label} of={YES_NO} none="Not set: leave it to me" value={p[k] === null ? '' : p[k] ? 'yes' : 'no'}
      onChange={(e) => set({ [k]: e.target.value ? e.target.value === 'yes' : null })} />
  )
  const save = async () => {
    const kept = await api.saveProfile(p)
    set(kept)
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
      <h3>More about you</h3>
      <Box label="What else is true about you, for the AI" wide rows={14} {...field('about')}
        placeholder={'Projects, skills and results that aren\'t on your resume.\nHow to describe something, and what to leave out.'}
        hint="The AI reads this with your resume when it tailors or reviews it, writes a letter or an answer, or prepares you for an interview. It is never put into an application form." />
      <FormEnd busy={busy} save="Save profile" />
    </form>
  )
}
