import { api } from '../../api'
import type { Profile } from '../../api'
import { Box } from '../form'
import { SaveBar } from './SaveBar'
import { useSaved } from './useSaved'

/** What's true about you beyond your resume. Only the AI reads it. */
export function FactsForm({ saved, onSaved }: { saved: Profile; onSaved: (p: Profile) => void }) {
  const { field, bar, onSubmit } = useSaved(saved, api.saveProfile, onSaved)
  return (
    <form className="settings-grid" onSubmit={onSubmit}>
      <div className="card">
        <Box label="What else is true about you" rows={24} {...field('about')}
          placeholder={'Projects, skills and results that aren\'t on your resume.\nWhat interests you, and a time something went wrong.\nHow to describe something, and what to leave out.'}
          hint="The AI reads this with your resume when it tailors or reviews it, writes a letter or an answer, or prepares you for an interview. It also writes the long answers in application forms from it. What you say you don't know is never claimed there, and a part headed “never put this in an answer” is told only as far as your resume tells it." />
      </div>
      <SaveBar {...bar} />
    </form>
  )
}
