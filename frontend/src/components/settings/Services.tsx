import type { ReactNode } from 'react'
import { api } from '../../api'
import type { SettingsData } from '../../api'
import { useLoad } from '../../hooks'
import { Row } from '../ui'

/** The AI, the search sources that need a key, form filling and LaTeX: whether each is set up, and how to. */
export function Services({ data }: { data: SettingsData }) {
  const { data: ai } = useLoad(api.aiStatus, 'quiet')
  const { data: autofill } = useLoad(api.autofillStatus, 'quiet')
  const { data: latex } = useLoad(api.latexStatus, 'quiet')

  return (
    <div className="card">
      <h2>Other services</h2>
      <StatusRow title="AI" ok={ai ? ai.available : null}>
        {ai ? `${ai.provider === 'claude_code' ? 'Claude Code' : 'Anthropic API'} · ${ai.detail}` : 'Checking…'}
        {ai?.usage && <div>{ai.usage}</div>}
      </StatusRow>
      {data.keyed_sources.map((k) => (
        <StatusRow key={k.id} title={k.name} ok={k.ready}>
          {k.about} {!k.ready && k.key_from}
        </StatusRow>
      ))}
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
      <StatusRow title="LaTeX → PDF" ok={latex ? latex.available : null}>
        {latex?.available ? `Compiling with ${latex.compiler}.` : 'Optional. Install Tectonic or MiKTeX, or upload PDFs from Overleaf.'}
      </StatusRow>
      <StatusRow title="Background checks" ok={data.features.scheduler}>
        Gmail every 15 minutes and discovery every 12 hours, while the backend is running.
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
