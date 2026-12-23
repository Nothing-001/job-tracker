import { useEffect, useState } from 'react'
import { useBeforeUnload, useBlocker } from 'react-router-dom'
import { useAction, useForm } from '../../hooks'
import { useConfirm, useToast } from '../Feedback'

/** Said by the pages that change what a check looks for. */
export const NEXT_CHECK = 'Saved. Press Check now on Discover to use it straight away.'

/** Asks before you leave changes that aren't saved: by the menu, another link, Back or closing the tab. */
function useAskBeforeLeaving(changed: boolean) {
  const confirm = useConfirm()
  const leaving = useBlocker(({ currentLocation: at, nextLocation: to }) => changed && at.pathname + at.search !== to.pathname + to.search)
  useEffect(() => {
    if (leaving.state !== 'blocked') return
    const ask = { title: 'Leave without saving?', message: 'What you changed on this page will be lost.', yes: 'Leave' }
    void confirm(ask).then((yes) => (yes ? leaving.proceed() : leaving.reset()))
  }, [leaving, confirm])
  useBeforeUnload((e) => changed && e.preventDefault())
}

/**
 * What a page of settings holds: the values saved last, and yours on top. Only what you changed is sent, so a page can't undo
 * what another page or device changed since it was opened. `bar` goes to its SaveBar. `round` counts saves and discards: as a
 * `key`, it makes the boxes that keep what you typed start again.
 */
export function useSaved<T extends object>(
  saved: T, send: (changes: Partial<T>) => Promise<T>, onSaved: (now: T) => void, said = 'Saved',
) {
  const toast = useToast()
  const form = useForm(saved)
  const { submit, busy, error } = useAction('both')
  const [round, setRound] = useState(0)

  const changes = Object.fromEntries(
    Object.entries(form.values).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(saved[k as keyof T])),
  ) as Partial<T>
  const changed = Object.keys(changes).length > 0
  useAskBeforeLeaving(changed)

  const startFrom = (now: T) => {
    form.set(now)
    setRound((n) => n + 1)
  }
  const save = async () => {
    const now = await send(changes)
    startFrom(now)
    onSaved(now)
    toast.success(said)
  }
  return { ...form, round, onSubmit: submit(save), bar: { changed, busy, error, onDiscard: () => startFrom(saved) } }
}
