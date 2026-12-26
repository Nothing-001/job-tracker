// Loading, polling, filling in a form and what happens when you press a button, written once for every page. They guard
// against an answer that arrives after you've moved on (to another tab, another search) and lands on what you're looking
// at now, against two polling loops at once, and against a button pressed twice.
import { startTransition, useCallback, useEffect, useEffectEvent, useRef, useState, useSyncExternalStore } from 'react'
import type { FormEvent, SetStateAction } from 'react'
import { useNavigationType } from 'react-router-dom'
import { useConfirm, useToast } from './components/Feedback'
import type { Question } from './components/Feedback'
import { keep, lastAnswer } from './kept'
import type { Ask } from './kept'

/**
 * Something from the server: loaded when the page opens, again whenever `ask` changes (wrap it in useCallback) or `again`
 * does, and on reload(). Only the newest request counts. A slower answer to an earlier one is dropped, and so is its error.
 * Until the answer is there, `data` is the last one to the same question, if that was kept (kept.ts). What went wrong is
 * shown as a toast, as `error` for a page with a place for it ('inline'), or not at all, for something the page can do
 * without ('quiet').
 */
export function useLoad<T>(ask: Ask<T>, show: 'toast' | 'inline' | 'quiet' = 'toast', again?: unknown) {
  const toast = useToast()
  const last = lastAnswer(ask)
  const [held, setHeld] = useState({ ask, data: last }) // an answer, and the question it belongs to
  if (held.ask !== ask && last !== null) setHeld({ ask, data: last }) // another question, which was answered before
  const [error, setError] = useState<string | null>(null)
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    let newest = true // until something else is asked, or the page is left
    ask().then(
      (answer) => {
        if (!newest) return
        // the same answer again changes nothing, so nothing is drawn again
        setHeld((h) => (h.ask === ask && JSON.stringify(h.data) === JSON.stringify(answer) ? h : { ask, data: answer }))
        setError(null)
      },
      (e: Error) => {
        if (!newest) return
        setError(e.message)
        if (show === 'toast') toast.error(e.message)
      },
    )
    return () => {
      newest = false
    }
  }, [ask, show, toast, turn, again])
  useEffect(() => keep(held.ask, held.data), [held])
  const setData = useCallback(
    (now: SetStateAction<T | null>) =>
      setHeld((h) => ({ ...h, data: typeof now === 'function' ? (now as (data: T | null) => T | null)(h.data) : now })),
    [],
  )
  return { data: held.data, setData, error, reload: useCallback(() => setTurn((n) => n + 1), []) }
}

type Key = string | number
type Work = () => Promise<unknown>

/**
 * Something you press a button for: saving, sending, deleting. run(work) does it once however often it's pressed, `busy`
 * says it's under way, and what goes wrong is shown as a toast, as `error` for a form with a place for it ('inline'), or
 * both. What should happen afterwards goes inside `work`; run() answers whether it all went through.
 * Give a key where several can be under way at once (a row's id): each is held to one at a time, and isBusy(key) is
 * about that one.
 */
export function useAction(show: 'toast' | 'inline' | 'both' = 'toast') {
  const toast = useToast()
  const confirm = useConfirm()
  const [running, setRunning] = useState<readonly Key[]>([])
  const [error, setError] = useState<string | null>(null)
  const underWay = useRef<Set<Key>>(new Set())
  const run = useCallback(
    async (work: Work, key: Key = ''): Promise<boolean> => {
      if (underWay.current.has(key)) return false
      underWay.current.add(key)
      setRunning([...underWay.current])
      setError(null)
      try {
        await work()
        return true
      } catch (e) {
        const message = (e as Error).message
        if (show !== 'toast') setError(message)
        if (show !== 'inline') toast.error(message)
        return false
      } finally {
        underWay.current.delete(key)
        setRunning([...underWay.current])
      }
    },
    [show, toast],
  )
  return {
    run,
    /** The same, once you've said yes: runIf({ title: 'Delete this draft?' }, work). */
    runIf: async (question: Question, work: Work, key?: Key) => (await confirm(question)) && run(work, key),
    /** For a form: <form onSubmit={submit(async () => …)}> */
    submit: (work: Work, key?: Key) => (e: FormEvent) => {
      e.preventDefault()
      void run(work, key)
    },
    busy: running.length > 0,
    isBusy: (key: Key) => running.includes(key),
    error,
    clearError: useCallback(() => setError(null), []),
  }
}

/** A box you emptied, stored as nothing: field('notes', orNull). */
export const orNull = (text: string) => text || null
/** A choice from a list of rows, or of none of them: field('application_id', idOrNull). */
export const idOrNull = (text: string) => (text ? Number(text) : null)

/**
 * What's in a form. field('city') is what an <input>, <select> or <textarea> needs to show and change that value, and
 * tick('remote_ok') what a checkbox needs. `as` turns the text into the value, when it isn't text.
 */
export function useForm<T extends object>(initial: T | (() => T)) {
  const [values, setValues] = useState(initial)
  const set = (part: Partial<T>) => setValues((v) => ({ ...v, ...part }))
  return {
    values,
    set,
    field: (name: keyof T, as: (text: string) => unknown = String) => ({
      value: (values[name] ?? '') as string | number,
      onChange: (e: { target: { value: string } }) => set({ [name]: as(e.target.value) } as Partial<T>),
    }),
    tick: (name: keyof T) => ({
      checked: values[name] as boolean,
      onChange: (e: { target: { checked: boolean } }) => set({ [name]: e.target.checked } as Partial<T>),
    }),
  }
}

/** Follows `value` once it has stopped changing for a moment: for a search box or a slider you're still moving. */
export function useSettled<T>(value: T, ms = 200): T {
  const [settled, setSettled] = useState(value)
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms)
    return () => clearTimeout(t)
  }, [value, ms])
  return settled
}

/** Whether the screen is like this: useMedia('(max-width: 960px)'). */
export function useMedia(query: string) {
  const follow = useCallback(
    (changed: () => void) => {
      const media = window.matchMedia(query)
      media.addEventListener('change', changed)
      return () => media.removeEventListener('change', changed)
    },
    [query],
  )
  return useSyncExternalStore(follow, () => window.matchMedia(query).matches)
}

/**
 * False while a page is first drawn and true right after, for what may come a moment later: a page with a long list then answers
 * your press sooner. Going back to a page, it's true from the start: the page opens where you left it, which may be far down.
 */
export function useRest() {
  const [rest, setRest] = useState(useNavigationType() === 'POP')
  useEffect(() => startTransition(() => setRest(true)), [])
  return rest
}

const PATIENCE = 5 // requests that may fail in a row before polling gives up: a phone's connection comes and goes

/**
 * Asks the server the same thing every `every` ms, from start() until `settled(answer)` is true, or until it can't be
 * reached (`failed`). There's one loop however often start() is called. It keeps going while the page changes around it,
 * and ends when you leave the page.
 */
export function usePolling<T>(options: {
  ask: () => Promise<T>
  settled: (answer: T) => boolean
  failed: (message: string) => void
  every: number
}) {
  const { every } = options
  const [on, setOn] = useState(false)
  const ask = useEffectEvent(options.ask)
  const settled = useEffectEvent(options.settled)
  const failed = useEffectEvent(options.failed)
  useEffect(() => {
    if (!on) return
    let left = false
    let misses = 0
    let timer: ReturnType<typeof setTimeout> | undefined
    const turn = async () => {
      let over = false
      try {
        const answer = await ask()
        if (left) return
        misses = 0
        over = settled(answer)
      } catch (e) {
        if (left) return
        over = ++misses >= PATIENCE
        if (over) failed((e as Error).message)
      }
      if (over) setOn(false)
      else timer = setTimeout(turn, every)
    }
    turn()
    return () => {
      left = true
      clearTimeout(timer)
    }
  }, [on, every])
  return useCallback(() => setOn(true), [])
}
