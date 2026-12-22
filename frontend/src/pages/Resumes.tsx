import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, label, ROLE_TYPES } from '../api'
import type { Resume } from '../api'
import { ReviewView, Score } from '../components/application/AIViews'
import { CopyButton, DownloadButton } from '../components/CopyButton'
import { ExternalLink } from '../components/ExternalLink'
import { useConfirm, useToast } from '../components/Feedback'
import Icon from '../components/Icon'
import Modal from '../components/Modal'
import { EmptyState, PageHeader, Skeleton, Spinner } from '../components/ui'
import { useAction, useLoad } from '../hooks'
import { resumeExt, safeHref } from '../util'

const isLatex = (s: string | null) => !!s && /\\documentclass|\\begin\{document\}/.test(s)

type Draft = { name: string; description: string; link: string; content: string }
const blank: Draft = { name: '', description: '', link: '', content: '' }

export default function Resumes() {
  const toast = useToast()
  const confirm = useConfirm()
  const pdf = useAction()
  const review = useAction('inline')
  const { run } = useAction()
  const [loadError, setLoadError] = useState<string | null>(null)
  const { data: items, reload: load } = useLoad(api.listResumes, setLoadError)
  const [latex, setLatex] = useState<{ available: boolean; compiler: string | null } | null>(null)
  const fileInput = useRef<HTMLInputElement>(null)
  const uploadFor = useRef<number | null>(null)
  const [editing, setEditing] = useState<Resume | 'new' | null>(null)
  const [openReview, setOpenReview] = useState<number | null>(null)
  const [target, setTarget] = useState('')

  useEffect(() => {
    api.latexStatus().then(setLatex).catch(() => {})
  }, [])

  const all = items ?? []
  const bases = all.filter((r) => r.parent_id === null)
  const children = (id: number) => all.filter((r) => r.parent_id === id)

  const remove = async (r: Resume) => {
    const ok = await confirm({
      title: `Delete "${r.name}"?`,
      message: 'Applications that used it will show no resume. Its uploaded PDF is deleted too.',
      confirmLabel: 'Delete',
      danger: true,
    })
    if (!ok) return
    run(async () => {
      await api.deleteResume(r.id)
      toast.success('Resume deleted')
      load()
    }, r.id)
  }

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
          {safeHref(r.link) && (
            <ExternalLink href={r.link} className="small-text">
              Open <Icon name="external" size={12} />
            </ExternalLink>
          )}
          {r.content && <CopyButton text={r.content} />}
          {r.content && <DownloadButton text={r.content} filename={`${r.name.replace(/\W+/g, '-')}.${resumeExt(r.content)}`} />}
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
        {r.pdf_path ? (
          <>
            <span>PDF attached</span>
            <button className="link small-text" onClick={() => pdf.run(() => api.downloadPdf(r.id, `${r.name.replace(/\W+/g, '-')}.pdf`), r.id)}>
              Download
            </button>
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
        subtitle="Paste each version's full text or LaTeX. AI review scores it and suggests fixes; tailoring from an application creates a child version per company. Attach a PDF to each version you apply with."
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
            <option value="">any role</option>
            {ROLE_TYPES.map((r) => (
              <option key={r} value={r}>
                {label(r)}
              </option>
            ))}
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
        <ul className="resume-list">{bases.flatMap((b) => [row(b), ...children(b.id).map((c) => row(c, true))])}</ul>
      )}
      {editing && (
        <Modal title={editing === 'new' ? 'Add resume version' : `Edit ${editing.name}`} onClose={() => setEditing(null)}>
          <ResumeForm
            initial={editing === 'new' ? blank : { name: editing.name, description: editing.description ?? '', link: editing.link ?? '', content: editing.content ?? '' }}
            onSubmit={async (d) => {
              const body = { name: d.name, description: d.description || null, link: d.link || null, content: d.content || null }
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

function ResumeForm({ initial, onSubmit, onCancel }: { initial: Draft; onSubmit: (d: Draft) => Promise<void>; onCancel: () => void }) {
  const [d, setD] = useState(initial)
  const { submit, busy, error } = useAction('inline')
  const set = (k: keyof Draft) => (e: { target: { value: string } }) => setD((p) => ({ ...p, [k]: e.target.value }))
  return (
    <form className="form-grid" onSubmit={submit(() => onSubmit(d))}>
      <label>
        Name *
        <input value={d.name} onChange={set('name')} placeholder="ML — RL + CNN" required autoFocus />
      </label>
      <label>
        Link
        <input type="url" value={d.link} onChange={set('link')} placeholder="Drive / Overleaf link" />
      </label>
      <label className="span2">
        What's different
        <input value={d.description} onChange={set('description')} placeholder="Projects, skills emphasised…" />
      </label>
      <label className="span2">
        Resume content (LaTeX, Markdown or plain text)
        <textarea className="mono" rows={16} value={d.content} onChange={set('content')} placeholder="Paste the full resume source here" />
      </label>
      {error && <div className="error span2">{error}</div>}
      <div className="actions span2">
        <button type="button" className="ghost" onClick={onCancel}>
          Cancel
        </button>
        <button className="primary" disabled={busy}>
          {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}
