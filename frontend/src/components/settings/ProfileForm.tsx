import { api } from '../../api'
import type { Profile } from '../../api'
import { Box, Choice } from '../form'
import Icon from '../Icon'
import { SaveBar } from './SaveBar'
import { useSaved } from './useSaved'

const YES_NO = [['yes', 'Yes'], ['no', 'No']] as const

/** What application forms ask for. */
export function ProfileForm({ saved, onSaved }: { saved: Profile; onSaved: (p: Profile) => void }) {
  const { values: p, set, field, bar, onSubmit } = useSaved(saved, api.saveProfile, onSaved)
  const text = (k: keyof Profile, label: string, placeholder = '', type = 'text') => <Box label={label} type={type} {...field(k)} placeholder={placeholder} />
  const yesNo = (k: 'work_authorized' | 'needs_sponsorship' | 'willing_to_relocate', label: string) => (
    <Choice label={label} of={YES_NO} none="Not set: leave it to me" value={p[k] === null ? '' : p[k] ? 'yes' : 'no'}
      onChange={(e) => set({ [k]: e.target.value ? e.target.value === 'yes' : null })} />
  )
  return (
    <form className="settings-grid" onSubmit={onSubmit}>
      <div className="card form-grid">
        <h3>You</h3>
        {text('first_name', 'First name')}
        {text('last_name', 'Last name')}
        {text('email', 'Email for applications', '', 'email')}
        {text('phone', 'Phone', '+91 …', 'tel')}
        {text('citizenship', 'Citizenship', 'India')}
        <span />
        <h3>Address</h3>
        {text('street', 'Street address', 'House, street, area')}
        {text('city', 'City', 'New Delhi')}
        {text('state', 'State', 'Delhi')}
        {text('postal_code', 'Postal code', '110001')}
        {text('country', 'Country')}
        <span />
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
        {text('current_title', 'Current or last job title', 'Software Intern, or Student')}
        {text('experience_years', 'Years of experience', '0')}
        {text('notice_period', 'Notice period / earliest start', 'Immediate')}
        {text('current_ctc', 'Current CTC')}
        {text('expected_ctc', 'Expected CTC')}
        <h3>Yes / no questions</h3>
        {yesNo('work_authorized', 'Authorised to work in India?')}
        {yesNo('needs_sponsorship', 'Need visa sponsorship?')}
        {yesNo('willing_to_relocate', 'Willing to relocate?')}
        {text('how_heard', '"How did you hear about us?"', 'Company website')}
        <h3>Only for forms that insist on it</h3>
        <Choice label="Gender" of={['Male', 'Female', 'Other'].map((g) => [g, g])} none="Not set: leave it to me" {...field('gender')} />
        {text('birth_date', 'Date of birth', '', 'date')}
        <p className="muted small-text span2" style={{ margin: 0 }}>
          <Icon name="shield" size={13} /> What you leave empty is left for you on the form. So are passwords, ID numbers such as Aadhaar and
          PAN, and boxes that accept terms.
        </p>
      </div>
      <SaveBar {...bar} />
    </form>
  )
}
