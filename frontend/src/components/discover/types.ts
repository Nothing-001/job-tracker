import type { Origin } from '../../api'
import { joined } from '../../util'

export type View = 'new' | 'saved' | 'added' | 'dismissed' | 'closed' | 'unverified' | 'sources' | 'rate'
export type From = 'all' | Origin

/** "22 somewhere else · 5 above your level": why openings a source listed weren't added. */
export const droppedText = (dropped: Record<string, number>, reasons: Record<string, string>) =>
  joined(Object.entries(dropped).sort((a, b) => b[1] - a[1]).map(([k, n]) => n > 0 && `${n} ${reasons[k] ?? k}`))
