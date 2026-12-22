import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { AIOutput, ApplicationDetail, Resume } from '../api'
import { PrepView, TailorView } from './AIViews'
import { CopyButton } from './CopyButton'
import { fmtUtc } from '../util'

type Tab = 'tailor' | 'cover_letter' | 'screening_answer' | 'prep'
const TABS: { k: Tab; t: string }[] = [
  { k: 'tailor', t: 'Tailor resume' },
  { k: 'cover_letter', t: 'Cover letter' },
  { k: 'screening_answer', t: 'Screening answer' },
  { k: 'prep', t: 'Interview prep' },
]

interface Props {
  app: ApplicationDetail
  resumes: Resume[]
  onChanged: () => void // reload application (status/resume may change)
}

export default function AIAssistant({ app, resumes, onChanged }: Props) {
  const [tab, setTab] = useState<Tab>('tailor')
  const [outputs, setOutputs] = useState<AIOutput[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [openId, setOpenId] = useState<number | null>(null)

  // Base versions are the sensible source for tailoring; any version with content works for the rest.
  const usable = resumes.filter((r) => (r.content ?? '').trim())
  const bases = usable.filter((r) => r.parent_id === null)
  const defaultResume = app.resume_version_id && usable.some((r) => r.id === app.resume_version_id) ? app.resume_version_id : (bases[0]?.id ?? null)
  const [resumeId, setResumeId] = useState<number | null>(defaultResume)
  const [tone, setTone] = useState('professional')
  const [words, setWords] = useState(250)
  const [question, setQuestion] = useState('')

  const loadOutputs = useCallback(() => {
    api.aiOutputs(app.id).then(setOutputs).catch(() => {})
  }, [app.id])
  useEffect(loadOutputs, [loadOutputs])

  const run = async () => {
    setBusy(true)
    setError(null)
    try {
      let out: AIOutput
      if (tab === 'tailor') out = (await api.tailor(app.id, effectiveId!)).output
      else if (tab === 'cover_letter') out = await api.coverLetter(app.id, { resume_id: effectiveId, tone, max_words: words })
      else if (tab === 'screening_answer') out = await api.answer(app.id, { question, resume_id: effectiveId })
      else out = await api.prep(app.id, { resume_id: effectiveId })
      setOpenId(out.id)
      loadOutputs()
      onChanged()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id: number) => {
    try {
      await api.deleteAIOutput(id)
    } catch (e) {
      setError((e as Error).message)
    }
    loadOutputs()
  }

  // The selectable list differs per tab (tailoring starts from base versions only), so resolve the
  // chosen id against it: a tailored version maps to its base, anything else falls back to the first option.
  const options = tab === 'tailor' ? bases : usable
  const chosen = usable.find((r) => r.id === resumeId)
  const effectiveId = options.some((r) => r.id === resumeId)
    ? resumeId
    : (chosen?.parent_id && options.some((r) => r.id === chosen.parent_id) ? chosen.parent_id : (options[0]?.id ?? null))

  const needsJD = (tab === 'tailor' || tab === 'prep') && !(app.jd_text ?? '').trim()
  const noResume = usable.length === 0
  const shown = outputs.filter((o) => o.kind === tab)

  return (
    <div className="card ai-card">
      <div className="section-head">
        <h2>✦ AI assistant</h2>
      </div>
      <div className="tabs">
        {TABS.map((t) => (
          <button key={t.k} className={`tab ${tab === t.k ? 'on' : ''}`} onClick={() => setTab(t.k)}>
            {t.t}
          </button>
        ))}
      </div>

      {noResume ? (
        <p className="muted">Paste your resume's text or LaTeX into a version on the Resumes page to use the AI tools.</p>
      ) : (
        <div className="ai-controls">
          <label>
            Resume
            <select value={effectiveId ?? ''} onChange={(e) => setResumeId(Number(e.target.value))}>
              {options.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          {tab === 'cover_letter' && (
            <>
              <label>
                Tone
                <select value={tone} onChange={(e) => setTone(e.target.value)}>
                  <option value="professional">Professional</option>
                  <option value="warm and direct">Warm and direct</option>
                  <option value="concise email">Short email</option>
                </select>
              </label>
              <label>
                Max words
                <input type="number" min={80} max={600} value={words} onChange={(e) => setWords(Number(e.target.value))} />
              </label>
            </>
          )}
          {tab === 'screening_answer' && (
            <label className="grow">
              Question from the form
              <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Why do you want to work at …?" />
            </label>
          )}
          <button
            className="primary"
            disabled={busy || needsJD || effectiveId === null || (tab === 'screening_answer' && question.trim().length < 3)}
            onClick={run}
          >
            {busy ? 'Working… (up to a minute)' : 'Generate'}
          </button>
        </div>
      )}
      {needsJD && <p className="muted small-text">Add the job description to this application (Edit) first.</p>}
      {tab === 'tailor' && !needsJD && !noResume && (
        <p className="muted small-text">
          Creates a new resume version “… → {app.company}” and sets it on this application. It only rewords and reorders what
          is already on your resume; anything the JD wants that you don't have is listed as a gap.
        </p>
      )}
      {error && <div className="error">{error}</div>}

      <div className="ai-history">
        {shown.map((o) => (
          <div key={o.id} className="ai-item">
            <div className="ai-item-head" onClick={() => setOpenId(openId === o.id ? null : o.id)}>
              <span>{openId === o.id ? '▾' : '▸'}</span>
              <span className="grow">{summary(o)}</span>
              <span className="muted small-text">{fmtUtc(o.created_at)}</span>
              <button
                className="ghost small danger"
                onClick={(e) => {
                  e.stopPropagation()
                  remove(o.id)
                }}
              >
                ✕
              </button>
            </div>
            {openId === o.id && <OutputBody o={o} company={app.company} />}
          </div>
        ))}
      </div>
    </div>
  )
}

function summary(o: AIOutput): string {
  switch (o.kind) {
    case 'tailor':
      return `Match ${o.output.match_score_before} → ${o.output.match_score_after}`
    case 'cover_letter':
      return o.output.subject || 'Cover letter'
    case 'screening_answer':
      return String(o.input.question ?? 'Answer')
    case 'prep':
      return `${o.output.likely_questions?.length ?? 0} likely questions, ${o.output.focus_topics?.length ?? 0} focus topics`
  }
}

function OutputBody({ o, company }: { o: AIOutput; company: string }) {
  if (o.kind === 'tailor') return <TailorView o={o.output} company={company} />
  if (o.kind === 'prep') return <PrepView o={o.output} />
  if (o.kind === 'cover_letter')
    return (
      <div className="ai-out">
        <div className="section-head">
          <b>Subject: {o.output.subject}</b>
          <CopyButton text={o.output.body} />
        </div>
        <p className="letter">{o.output.body}</p>
      </div>
    )
  return (
    <div className="ai-out">
      <div className="section-head">
        <span />
        <CopyButton text={o.output.answer} />
      </div>
      <p className="letter">{o.output.answer}</p>
      {o.output.notes && <div className="warn-box">{o.output.notes}</div>}
    </div>
  )
}
