import { useState } from 'react'
import { api } from '../../api'
import type { ApplicationDetail, AutofillResult } from '../../api'
import { useAction, useLoad, usePolling } from '../../hooks'

const FILL_WAIT = 3 * 60_000 // how long the page waits for the browser to finish filling a form

export interface FillState {
  message: string
  warnings: string[]
  result: AutofillResult | null
  waiting: boolean
}

/** Filling the job's application form in a browser window on this computer: whether it can, starting it, and what came
 * of it (FillCard shows that). */
export function useFormFilling(app: Pick<ApplicationDetail, 'id' | 'job_url' | 'resume_version_id'> | null, onStarted: () => void) {
  const { run, isBusy } = useAction()
  const { data: autofill } = useLoad(api.autofillStatus, 'quiet')
  const [fill, setFill] = useState<FillState | null>(null)
  const [filledSince, setFilledSince] = useState(0)
  const watch = usePolling({
    ask: () => api.autofillResult(app!.id),
    every: 3000,
    settled: (r) => {
      const done = r.status === 'done'
      const over = done || Date.now() - filledSince > FILL_WAIT
      if (over) setFill((f) => f && { ...f, result: done ? r : f.result, waiting: false })
      return over
    },
    failed: () => setFill((f) => f && { ...f, waiting: false }),
  })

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
      setFill({ message: r.message, warnings: r.warnings, result: null, waiting: true })
      setFilledSince(Date.now())
      onStarted()
      watch()
    }, 'fill')

  return { fill, start, blocked, busy: isBusy('fill'), close: () => setFill(null) }
}
