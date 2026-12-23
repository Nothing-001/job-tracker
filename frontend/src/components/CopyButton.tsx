import { useState } from 'react'
import { api } from '../api'
import type { Resume } from '../api'
import { useAction } from '../hooks'
import { saveAs } from '../util'

export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [done, setDone] = useState(false)
  return (
    <button
      type="button"
      className="ghost small"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text)
          setDone(true)
          setTimeout(() => setDone(false), 1500)
        } catch {
          /* clipboard blocked */
        }
      }}
    >
      {done ? 'Copied' : label}
    </button>
  )
}

/** A resume version's PDF, ready to send. */
export function PdfButton({ of }: { of: Resume }) {
  const { run, busy } = useAction()
  return (
    <button type="button" className="small" disabled={busy} onClick={() => run(() => api.downloadPdf(of))}>
      {busy ? 'Making it…' : 'Download PDF'}
    </button>
  )
}

export function DownloadButton({ text, filename, label = 'Download' }: { text: string; filename: string; label?: string }) {
  return (
    <button type="button" className="ghost small" onClick={() => saveAs(new Blob([text], { type: 'text/plain;charset=utf-8' }), filename)}>
      {label}
    </button>
  )
}
