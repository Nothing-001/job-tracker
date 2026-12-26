import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ROLE_TYPES } from '../api'
import type { Resume, ResumeFields } from '../api'
import { ReviewView, Score } from '../components/application/AIViews'
import { CopyButton, DownloadButton } from '../components/CopyButton'
import { ExternalLink } from '../components/ExternalLink'
import { useToast } from '../components/Feedback'
import { Box, FormEnd, Options } from '../components/form'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { EmptyState, PageHeader, Skeleton, Spinner } from '../components/ui'
import { orNull, useAction, useForm, useLoad } from '../hooks'
import { kept } from '../kept'
import { glides } from '../motion'
import { fileName, hasPdf, isLatex, resumeExt, safeHref } from '../util'

const versions = kept('resumes', api.listResumes)
const BLANK: ResumeFields = { name: '', description: null, link: null, content: null }

export default function Resumes() {
  const toast = useToast()
  const pdf = useAction()
  const review = useAction('inline')
  const { runIf } = useAction()
  const { data: items, reload: load, error: loadError } = useLoad(versions(), 'inline')
  const { data: latex } = useLoad(api.latexStatus, 'quiet')
  const fileInput = useRef<HTMLInputElement>(null)
  const uploadFor = useRef<number | null>(null)
  const [editing, setEditing] = useState<Resume | 'new' | null>(null)
  const [openReview, setOpenReview] = useState<number | null>(null)
  const [target, setTarget] = useState('')

  const all = items ?? []
  const bases = all.filter((r) => r.parent_id === null)
  const children = (id: number) => all.filter((r) => r.parent_id === id)

  const remove = (r: Resume) =>
    runIf(
      { title: `Delete "${r.name}"?`, message: 'Applications that used it will show no resume. Its uploaded PDF is deleted too.' },
      async () => {
        await api.deleteResume(r.id)
        toast.success('Resume deleted')
        load()
      },
      r.id,
    )

  const pickPdf = (r: Resume) => {
    uploadFor.current = r.id
    fileInput.current?.click()
  }
  const uploadPdf = (file: File | undefined) => {
    const id = uploadFor.current
    if (!file || id === null) return
    if (file.size > 5_000_000) return toast.error('That PDF is over 5 MB.')
    pdf.run(async () => {
      await api.uploadPdf(id, file)
      toast.success('PDF attached: it will be uploaded when you fill applications')
      load()
    }, id)
  }
  const removePdf = (r: Resume) =>
    runIf(
      { title: 'Take the attached PDF off?', message: "It's deleted from the app. From then on, this version's PDF is made from its text." },
      async () => {
        await api.removePdf(r.id)
        load()
      },
      r.id,
    )
  const compile = (r: Resume) =>
    pdf.run(async () => {
      await api.compilePdf(r.id)
      toast.success('Compiled to PDF')
      load()
    }, r.id)

  const startReview = (r: Resume) =>
    review.run(async () => {
      await api.reviewResume(r.id, { target_role_type: target || null })
      setOpenReview(r.id)
      load()
    }, r.id)

  const row = (r: Resume, child = false) => (
    <li key={r.id} className={`card resume ${child ? 'child' : ''}`}>
      <div className="resume-head">
        <div className="grow">
          <strong>{r.name}</strong>
          {r.description && <div className="muted">{r.description}</div>}
          {!r.content && <div className="warn-text small-text">No content yet: paste it to enable AI review and tailoring.</div>}
          {r.application_id && (
            <Link className="small-text" to={`/applications/${r.application_id}`}>
              Open application →
            </Link>
          )}
        </div>
        {r.review && (
          <button className="ghost score-btn" onClick={() => setOpenReview(openReview === r.id ? null : r.id)}>
            <Score value={r.review.overall_score} />
          </button>
        )}
        <div className="head-actions">
          {safeHref(r.link) && <ExternalLink href={r.link} className="small-text" icon>Open</ExternalLink>}
          {r.content && <CopyButton text={r.content} />}
          {r.content && <DownloadButton label="Text" text={r.content} filename={`${fileName(r.name)}.${resumeExt(r.content)}`} />}
          <button className="small" disabled={!r.content || review.busy} onClick={() => startReview(r)}>
            {review.isBusy(r.id) ? <Spinner /> : <Icon name="sparkle" size={14} />} {review.isBusy(r.id) ? 'Reviewing…' : r.review ? 'Re-review' : 'Review'}
          </button>
          <button className="ghost small" onClick={() => setEditing(r)} aria-label={`Edit ${r.name}`}>
            <Icon name="edit" size={14} />
          </button>
          <button className="ghost danger small" onClick={() => remove(r)} aria-label={`Delete ${r.name}`}>
            <Icon name="trash" size={14} />
          </button>
        </div>
      </div>
      <div className="pdf-row">
        <Icon name="file" size={14} />
        {hasPdf(r) ? (
          <>
            <span>{r.pdf_path ? 'PDF attached' : 'PDF made from the text'}</span>
            <button className="link small-text" onClick={() => pdf.run(() => api.downloadPdf(r), r.id)}>
              Download
            </button>
            {r.pdf_path && hasPdf({ ...r, pdf_path: null }) && (
              <button className="link small-text" onClick={() => removePdf(r)}>
                Make it from the text instead
              </button>
            )}
          </>
        ) : (
          <span className="muted">No PDF yet: application forms need one to upload.</span>
        )}
        <span className="grow" />
        {pdf.isBusy(r.id) && <Spinner />}
        {isLatex(r.content) && latex?.available && (
          <button className="ghost small" disabled={pdf.busy} onClick={() => compile(r)} title={`Compile with ${latex.compiler}`}>
            <Icon name="bolt" size={14} /> Compile LaTeX
          </button>
        )}
        <button className="ghost small" disabled={pdf.busy} onClick={() => pickPdf(r)}>
          <Icon name="upload" size={14} /> {r.pdf_path ? 'Replace PDF' : 'Upload PDF'}
        </button>
      </div>
      {openReview === r.id && r.review && <ReviewView r={r.review} />}
    </li>
  )

  return (
    <div className="wide">
      <PageHeader
        title="Resumes"
        subtitle="Paste each version's full text or LaTeX. AI review scores it and suggests fixes; tailoring from an application creates a child version per company. Every version with text has a one-page PDF, made from it."
        actions={
          <button className="primary" onClick={() => setEditing('new')}>
            <Icon name="plus" /> Add version
          </button>
        }
      />
      <input ref={fileInput} type="file" accept="application/pdf,.pdf" hidden
        onChange={(e) => {
          uploadPdf(e.target.files?.[0])
          e.target.value = '' // so the same file can be picked again
        }} />
      <div className="toolbar">
        <label className="check">
          Review for
          <select value={target} onChange={(e) => setTarget(e.target.value)}>
            <Options of={ROLE_TYPES} none="any role" />
          </select>
        </label>
      </div>
      {(loadError ?? review.error) && <div className="error">{loadError ?? review.error}</div>}
      {items === null ? (
        <Skeleton rows={3} />
      ) : bases.length === 0 ? (
        <EmptyState icon="file" title="Add your first resume" action={<button className="primary" onClick={() => setEditing('new')}>Add version</button>}>
          Paste the LaTeX or text of your resume. Discover ranks openings against it, and the AI can review and tailor it.
        </EmptyState>
      ) : (
        <ul className="resume-list" ref={glides}>{bases.flatMap((b) => [row(b), ...children(b.id).map((c) => row(c, true))])}</ul>
      )}
      {editing && (
        <Modal title={editing === 'new' ? 'Add resume version' : `Edit ${editing.name}`} onClose={() => setEditing(null)}>
          <ResumeForm
            initial={editing === 'new' ? BLANK : editing}
            onSubmit={async ({ name, description, link, content }) => {
              const body = { name, description, link, content }
              if (editing === 'new') await api.createResume(body)
              else await api.updateResume(editing.id, body)
              setEditing(null)
              toast.success('Saved')
              load()
            }}
            onCancel={() => setEditing(null)}
          />
        </Modal>
      )}
    </div>
  )
}

function ResumeForm({ initial, onSubmit, onCancel }: { initial: ResumeFields; onSubmit: (d: ResumeFields) => Promise<void>; onCancel: () => void }) {
  const { values, field } = useForm(initial)
  const { submit, busy, error } = useAction('inline')
  return (
    <form className="form-grid" onSubmit={submit(() => onSubmit(values))}>
      <Box label="Name *" {...field('name')} placeholder="ML — RL + CNN" required autoFocus />
      <Box label="Link" type="url" {...field('link', orNull)} placeholder="Drive / Overleaf link" />
      <Box label="What's different" wide {...field('description', orNull)} placeholder="Projects, skills emphasised…" />
      <Box label="Resume content (LaTeX, Markdown or plain text)" wide className="mono" rows={16} {...field('content', orNull)}
        placeholder="Paste the full resume source here" />
      <FormEnd busy={busy} error={error} onCancel={onCancel} />
    </form>
  )
}
