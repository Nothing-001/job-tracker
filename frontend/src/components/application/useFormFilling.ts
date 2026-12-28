import { useEffect, useState } from 'react'
import { api } from '../../api'
import type { ApplicationDetail, AutofillResult } from '../../api'
import { useAction, useLoad, usePolling } from '../../hooks'

const OPENING = 60_000 // how long the browser window gets to open

export interface FillState {
  message: string
  warnings: string[]
  /** How it's going, once the window is open. */
  now: AutofillResult | null
  /** The window never opened, or the server went away. */
  lost: boolean
}

/** Filling the job's application form in a browser window on this computer: whether it can, starting it, and how it's going until
 * you close that window (FillCard shows that). */
export function useFormFilling(app: Pick<ApplicationDetail, 'id' | 'job_url' | 'resume_version_id' | 'filling'> | null, onStarted: () => void) {
  const { run, isBusy } = useAction()
  const { data: autofill } = useLoad(api.autofillStatus, 'quiet')
  const [fill, setFill] = useState<FillState | null>(null)
  const [openingSince, setOpeningSince] = useState(0)
  const watch = usePolling({
    ask: () => api.autofillResult(app!.id),
    every: 2000,
    settled: (r) => {
      const lost = r.state === 'none' && Date.now() - openingSince > OPENING
      setFill((f) => f && { ...f, now: r.state === 'none' ? null : r, lost })
      return lost || r.state === 'ended'
    },
    failed: () => setFill((f) => f && { ...f, lost: true }),
  })

  // You've come back to the page, or loaded it again, and the window is still open.
  const isOpen = app?.filling ?? false
  useEffect(() => {
    if (!isOpen) return
    setFill((f) => f ?? { message: '', warnings: [], now: null, lost: false })
    watch()
  }, [isOpen, watch])

  const blocked = !autofill
    ? 'Checking…'
    : !autofill.enabled
      ? 'Form filling is turned off on this server.'
      : !autofill.is_owner
        ? "Form filling works only for this computer's owner account."
        : !autofill.playwright_installed
          ? 'Install Playwright first (see Settings → Backups and status).'
          : !app?.job_url
            ? 'Add the job link (Edit) first.'
            : ''

  const start = () =>
    app &&
    run(async () => {
      const r = await api.autofill(app.id, app.resume_version_id)
      setFill({ message: r.message, warnings: r.warnings, now: null, lost: false })
      setOpeningSince(Date.now())
      onStarted()
      watch()
    }, 'fill')

  /** The form it asks about is the company's, you say. */
  const goOn = () =>
    app &&
    run(async () => {
      const now = await api.autofillGoOn(app.id)
      setFill((f) => f && { ...f, now })
    }, 'go on')

  /** An answer to one of the form's questions that you've read: it goes into the form. */
  const approve = async (id: number, answer: string) => {
    const now = await api.approveAnswer(app!.id, id, answer)
    setFill((f) => f && { ...f, now })
  }

  return { fill, start, goOn, draft: () => api.draftAnswers(app!.id), approve, blocked, busy: isBusy('fill'), close: () => setFill(null) }
}
