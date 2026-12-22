import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { api } from '../../api'
import type { AIStatus, AutofillStatus, SettingsData } from '../../api'

/** The AI, the search sources that need a key, form filling and LaTeX: whether each is set up, and how to. */
export function Services({ data }: { data: SettingsData }) {
  const [ai, setAi] = useState<AIStatus | null>(null)
  const [autofill, setAutofill] = useState<AutofillStatus | null>(null)
  const [latex, setLatex] = useState<{ available: boolean; compiler: string | null } | null>(null)
  useEffect(() => {
    api.aiStatus().then(setAi).catch(() => {})
    api.autofillStatus().then(setAutofill).catch(() => {})
    api.latexStatus().then(setLatex).catch(() => {})
  }, [])

  return (
    <div className="card">
      <h2>Other services</h2>
      <StatusRow title="AI" ok={ai ? ai.available : null}>
        {ai ? `${ai.provider === 'claude_code' ? 'Claude Code' : 'Anthropic API'} · ${ai.detail}` : 'Checking…'}
        {ai?.usage && <div className="muted small-text">{ai.usage}</div>}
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

function StatusRow({ title, ok, children, action }: { title: string; ok: boolean | null; children: ReactNode; action?: ReactNode }) {
  return (
    <div className="setting-row">
      <div>
        <div style={{ fontWeight: 600, display: 'flex', gap: 8, alignItems: 'center' }}>
          {title}
          {ok !== null && <span className={`tag ${ok ? 'st-ok' : 'st-error'}`}>{ok ? 'Ready' : 'Not set up'}</span>}
        </div>
        <div className="muted small-text">{children}</div>
      </div>
      {action}
    </div>
  )
}
