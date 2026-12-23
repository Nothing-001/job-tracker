import { useState } from 'react'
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

export function DownloadButton({ text, filename }: { text: string; filename: string }) {
  return (
    <button type="button" className="ghost small" onClick={() => saveAs(new Blob([text], { type: 'text/plain;charset=utf-8' }), filename)}>
      Download
    </button>
  )
}
