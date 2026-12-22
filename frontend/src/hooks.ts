// Loading, polling and what happens when you press a button, written once for every page. They guard against an answer
// that arrives after you've moved on (to another tab, another search) and lands on what you're looking at now, against
// two polling loops at once, and against a button pressed twice.
import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { useToast } from './components/Feedback'

/**
 * Something from the server: loaded when the page opens, again whenever `ask` changes (wrap it in useCallback), and on
 * reload(). Only the newest request counts. A slower answer to an earlier one is dropped, and so is its error.
 * onError gets the message (a toast unless you pass one; it has to keep its identity, like a state setter does).
 */
export function useLoad<T>(ask: () => Promise<T>, onError?: (message: string) => void) {
  const toast = useToast()
  const failed = onError ?? toast.error
  const [data, setData] = useState<T | null>(null)
  const [turn, setTurn] = useState(0)
  useEffect(() => {
    let newest = true // until something else is asked, or the page is left
    ask().then(
      (answer) => newest && setData(answer),
      (e: Error) => newest && failed(e.message),
    )
    return () => {
      newest = false
    }
  }, [ask, failed, turn])
  return { data, setData, reload: useCallback(() => setTurn((n) => n + 1), []) }
}

type Key = string | number

/**
 * Something you press a button for: saving, sending, deleting. run(work) does it once however often it's pressed, `busy`
 * says it's under way, and what goes wrong is shown as a toast, as `error` for a form with a place for it ('inline'), or
 * both. What should happen afterwards goes inside `work`; run() answers whether it all went through.
 * Give a key where several can be under way at once (a row's id): each is held to one at a time, and isBusy(key) is
 * about that one.
 */
export function useAction(show: 'toast' | 'inline' | 'both' = 'toast') {
  const toast = useToast()
  const [running, setRunning] = useState<readonly Key[]>([])
  const [error, setError] = useState<string | null>(null)
  const underWay = useRef<Set<Key>>(new Set())
  const run = useCallback(
    async (work: () => Promise<unknown>, key: Key = ''): Promise<boolean> => {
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
    /** For a form: <form onSubmit={submit(async () => …)}> */
    submit: (work: () => Promise<unknown>) => (e: FormEvent) => {
      e.preventDefault()
      void run(work)
    },
    busy: running.length > 0,
    isBusy: (key: Key) => running.includes(key),
    error,
    clearError: useCallback(() => setError(null), []),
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
  return { polling: on, start: useCallback(() => setOn(true), []) }
}
