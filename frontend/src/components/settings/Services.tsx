import type { ReactNode } from 'react'
import { api } from '../../api'
import type { SettingsData } from '../../api'
import { useLoad } from '../../hooks'
import { Row } from '../ui'

/** The AI, form filling and the background checks: whether each works, and what to do if not. */
export function Services({ data }: { data: SettingsData }) {
  const { data: ai } = useLoad(api.aiStatus, 'quiet')
  const { data: autofill } = useLoad(api.autofillStatus, 'quiet')

  return (
    <div className="card">
      <h2>Services</h2>
      <StatusRow title="AI" ok={ai ? ai.available : null}>
        {ai ? `${ai.provider === 'claude_code' ? 'Claude Code' : 'Anthropic API'} · ${ai.detail}` : 'Checking…'}
        {ai?.usage && <div>{ai.usage}</div>}
      </StatusRow>
      <StatusRow title="Form autofill" ok={autofill ? autofill.enabled && autofill.playwright_installed && autofill.is_owner : null}>
        {!autofill
          ? 'Checking…'
          : !autofill.enabled
            ? 'Turned off on this server.'
            : !autofill.is_owner
              ? 'Available to the owner account of this computer only.'
              : autofill.playwright_installed
                ? `Opens forms in ${autofill.browser === 'msedge' ? 'Microsoft Edge' : autofill.browser}.`
                : 'Install Playwright: .venv\\Scripts\\python -m pip install playwright'}
      </StatusRow>
      <StatusRow title="Background checks" ok={data.features.scheduler}>
        Gmail every 15 minutes and new jobs every 12 hours, while the laptop is on.
      </StatusRow>
    </div>
  )
}

/** `ok` is null while it's being checked. */
function StatusRow({ title, ok, children }: { title: string; ok: boolean | null; children: ReactNode }) {
  return (
    <Row title={title} tag={ok !== null && <span className={`tag ${ok ? 'st-ok' : 'st-error'}`}>{ok ? 'Ready' : 'Not set up'}</span>}>
      {children}
    </Row>
  )
}
