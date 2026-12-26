import { useCallback, useState } from 'react'
import { api } from '../../api'
import type { AIKind, AIOutput, ApplicationDetail, Resume } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { glides } from '../../motion'
import { fmtUtc } from '../../util'
import { CopyButton } from '../CopyButton'
import { Box, Choice } from '../form'
import { Tabs } from '../ui'
import { Cut, PrepView, TailorView } from './AIViews'

const TABS: { k: AIKind; label: string }[] = [
  { k: 'tailor', label: 'Tailor resume' },
  { k: 'cover_letter', label: 'Cover letter' },
  { k: 'screening_answer', label: 'Screening answer' },
  { k: 'prep', label: 'Interview prep' },
]
const TONES = [['professional', 'Professional'], ['warm and direct', 'Warm and direct'], ['concise email', 'Short email']] as const

interface Props {
  app: ApplicationDetail
  resumes: Resume[]
  onChanged: () => void // reload application (status/resume may change)
}

export default function AIAssistant({ app, resumes, onChanged }: Props) {
  const [tab, setTab] = useState<AIKind>('tailor')
  const { data: outputs, reload: loadOutputs } = useLoad(useCallback(() => api.aiOutputs(app.id), [app.id]), 'quiet')
  const { run, isBusy, error } = useAction('inline')
  const busy = isBusy('write')
  const [openId, setOpenId] = useState<number | null>(null)

  // Base versions are the sensible source for tailoring; any version with content works for the rest.
  const usable = resumes.filter((r) => (r.content ?? '').trim())
  const bases = usable.filter((r) => r.parent_id === null)
  const [chosen, setChosen] = useState(app.resume_version_id)
  const [tone, setTone] = useState('professional')
  const [words, setWords] = useState(250)
  const [question, setQuestion] = useState('')

  const write = () =>
    run(async () => {
      let out: AIOutput
      if (tab === 'tailor') out = (await api.tailor(app.id, resumeId!)).output
      else if (tab === 'cover_letter') out = await api.coverLetter(app.id, { resume_id: resumeId, tone, max_words: words })
      else if (tab === 'screening_answer') out = await api.answer(app.id, { question, resume_id: resumeId })
      else out = await api.prep(app.id, { resume_id: resumeId })
      setOpenId(out.id)
      loadOutputs()
      onChanged()
    }, 'write')
  const remove = async (id: number) => {
    await run(() => api.deleteAIOutput(id), id)
    loadOutputs()
  }

  // Tailoring starts from base versions only, so there a tailored version stands for the one it was made from. An
  // application without a resume (one added from Discover) starts from your newest.
  const options = tab === 'tailor' ? bases : usable
  const parent = usable.find((r) => r.id === chosen)?.parent_id
  const resumeId = [chosen, parent, bases.at(-1)?.id, options[0]?.id].find((id) => options.some((r) => r.id === id)) ?? null

  const needsJD = (tab === 'tailor' || tab === 'prep') && !(app.jd_text ?? '').trim()
  const noResume = usable.length === 0
  const shown = outputs?.filter((o) => o.kind === tab) ?? []

  return (
    <div className="card ai-card">
      <div className="section-head">
        <h2>✦ AI assistant</h2>
      </div>
      <Tabs tabs={TABS} value={tab} onChange={setTab} />

      {noResume ? (
        <p className="muted">Paste your resume's text or LaTeX into a version on the Resumes page to use the AI tools.</p>
      ) : (
        <div className="ai-controls">
          <Choice label="Resume" of={options.map((r) => [r.id, r.name])} value={resumeId ?? ''} onChange={(e) => setChosen(Number(e.target.value))} />
          {tab === 'cover_letter' && (
            <>
              <Choice label="Tone" of={TONES} value={tone} onChange={(e) => setTone(e.target.value)} />
              <Box label="Max words" type="number" min={80} max={600} value={words} onChange={(e) => setWords(Number(e.target.value))} />
            </>
          )}
          {tab === 'screening_answer' && (
            <Box label="Question from the form" wide value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="Why do you want to work at …?" />
          )}
          <button
            className="primary"
            disabled={busy || needsJD || resumeId === null || (tab === 'screening_answer' && question.trim().length < 3)}
            onClick={write}
          >
            {busy ? 'Working… (up to a minute)' : 'Generate'}
          </button>
        </div>
      )}
      {needsJD && <p className="muted small-text">Add the job description to this application (Edit) first.</p>}
      {tab === 'tailor' && !needsJD && !noResume && (
        <p className="muted small-text">
          Creates a new resume version “… → {app.company}” with its own PDF and sets it on this application. It only uses your
          resume and your facts (Settings → Facts for the AI); anything the job wants that you don't have is listed as a gap.
        </p>
      )}
      {error && <div className="error">{error}</div>}

      <div className="ai-history" ref={glides}>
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
            {openId === o.id && <OutputBody o={o} company={app.company} resumes={resumes} />}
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

function OutputBody({ o, company, resumes }: { o: AIOutput; company: string; resumes: Resume[] }) {
  if (o.kind === 'tailor') return <TailorView o={o.output} company={company} version={resumes.find((r) => r.id === o.input.tailored_resume_id)} />
  if (o.kind === 'prep') return <PrepView o={o.output} />
  if (o.kind === 'cover_letter')
    return (
      <div className="ai-out">
        <div className="section-head">
          <b>Subject: {o.output.subject}</b>
          <CopyButton text={o.output.body} />
        </div>
        <p className="letter">{o.output.body}</p>
        <Cut of={o.output.cut} />
      </div>
    )
  return (
    <div className="ai-out">
      <div className="section-head">
        <span />
        <CopyButton text={o.output.answer} />
      </div>
      <p className="letter">{o.output.answer}</p>
      <Cut of={o.output.cut} />
      {o.output.notes && <div className="warn-box">{o.output.notes}</div>}
    </div>
  )
}
