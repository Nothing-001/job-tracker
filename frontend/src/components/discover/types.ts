import type { Origin } from '../../api'

export type View = 'new' | 'saved' | 'added' | 'dismissed' | 'closed' | 'unverified' | 'sources' | 'rate'
export type From = 'all' | Origin

// Between the parts of a detail line. The no-break space keeps each dot at the end of a line when the text
// wraps on a phone, never at the start of the next one.
export const SEP = '\u00a0· '

/** "22 somewhere else · 5 above your level": why openings a source listed weren't added. */
export function droppedText(dropped: Record<string, number> | undefined, reasons: Record<string, string>): string {
  return Object.entries(dropped ?? {})
    .filter(([, n]) => n > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([k, n]) => `${n} ${reasons[k] ?? k}`)
    .join(' · ')
}
