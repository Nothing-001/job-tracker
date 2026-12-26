// A page you come back to is there at once, and as you left it: it shows what the server answered last until it answers again
// (kept), with the tab, the search and the rest you had chosen (useHere).
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'

/** A question to the server. One made by kept() has a key, and its last answer is kept under that. */
export type Ask<T> = (() => Promise<T>) & { key?: string }

const answers = new Map<string, unknown>()
const MOST = 30 // every search you type is a question of its own

/**
 * Questions whose last answers are kept: const emails = kept('emails', (kind: string) => api.emails({ category: kind })), and in the
 * page useLoad(emails('offer')). For what a page lists or counts. A form shouldn't start from an answer that may be out of date.
 */
export function kept<A extends unknown[], T>(name: string, how: (...about: A) => Promise<T>) {
  const asks = new Map<string, Ask<T>>()
  return (...about: A): Ask<T> => {
    const key = name + JSON.stringify(about)
    const ask = asks.get(key) ?? Object.assign(() => how(...about), { key })
    asks.set(key, ask) // the same one every time, so nothing is asked twice
    return ask
  }
}

export const lastAnswer = <T>({ key }: Ask<T>): T | null => (key === undefined ? null : ((answers.get(key) as T | undefined) ?? null))

export function keep<T>({ key }: Ask<T>, answer: T | null) {
  if (key === undefined || answer === null) return
  answers.delete(key) // so the newest is last
  answers.set(key, answer)
  if (answers.size > MOST) answers.delete(answers.keys().next().value!)
}

const chosen = new Map<string, unknown>() // by the page's place in the browser's history

/** Something you choose on a page, like a tab or a search. Back finds it as you left it; a link to the page starts from `first`. */
export function useHere<T>(name: string, first: T) {
  const here = `${useLocation().key} ${name}`
  const [value, setValue] = useState(() => (chosen.has(here) ? (chosen.get(here) as T) : first))
  useEffect(() => void chosen.set(here, value), [here, value])
  return [value, setValue] as const
}

/** When you sign out: the next account mustn't see any of it, not even for a moment. */
export const forgetAll = () => {
  answers.clear()
  chosen.clear()
}
