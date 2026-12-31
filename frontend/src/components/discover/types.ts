import type { Origin, PostingPage, PostingQuery } from '../../api'
import { joined, plural } from '../../util'

export type View = 'new' | 'saved' | 'added' | 'dismissed' | 'closed' | 'unverified' | 'sources' | 'rate'
export type From = 'all' | Origin

/** What narrows a Discover list, besides its tab. */
export interface Chosen {
  q: string
  from: From
  sort: NonNullable<PostingQuery['sort']>
  /** the lowest score; null: your own, from Settings */
  min: number | null
  /** the lowest pay, in lakhs of rupees a year; 0: any, null: your own */
  pay: number | null
}
export const NOTHING_CHOSEN: Chosen = { q: '', from: 'all', sort: 'match', min: null, pay: null }

/** What the lowest pay leaves out: "52 more jobs pay less than ₹10 LPA, 42 of them only by an estimate. Lower …". */
export function paysLessText({ pays_less: n, by_estimate: guessed }: PostingPage, pay: number): string {
  if (n === 0 || pay === 0) return '' // the answer can still be the one for the pay before
  const estimate = guessed === 0 ? '' : n === 1 ? ', by an estimate' : `, ${guessed === n ? 'all' : guessed} of them only by an estimate`
  return `${plural(n, 'more job')} ${n === 1 ? 'pays' : 'pay'} less than ₹${pay} LPA${estimate}. Lower the minimum pay to see ${n === 1 ? 'it' : 'them'}.`
}

/** "22 somewhere else · 5 above your level": why openings a source listed weren't added. */
export const droppedText = (dropped: Record<string, number>, reasons: Record<string, string>) =>
  joined(Object.entries(dropped).sort((a, b) => b[1] - a[1]).map(([k, n]) => n > 0 && `${n} ${reasons[k] ?? k}`))
