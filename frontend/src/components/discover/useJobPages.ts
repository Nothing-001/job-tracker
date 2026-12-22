// One group of jobs on a Discover tab, a page at a time. The server sorts, filters and counts (it sees every job); this
// keeps the pages you've opened, and follows what you do to a job in them.
import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../../api'
import type { Posting, PostingPage, PostingQuery } from '../../api'
import { useLoad } from '../../hooks'
import { useToast } from '../Feedback'

export const PAGE = 50
const MOST = 500 // the most the server sends at once

export interface JobPages {
  /** null while the first page loads, and when nothing is asked for */
  page: PostingPage | null
  loadingMore: boolean
  more: () => void
  reload: () => void
  /** Show a job as it is now. */
  change: (p: Posting) => void
  /** A job left this tab: you saved, dismissed or closed it. */
  drop: (p: Posting) => void
}

/** query: what to list, or null for nothing. Keep its identity (useMemo) while it asks for the same thing. */
export function useJobPages(query: PostingQuery | null): JobPages {
  const toast = useToast()
  const [loadingMore, setLoadingMore] = useState(false)
  const shown = useRef<{ query: PostingQuery | null; count: number }>({ query: null, count: 0 })

  const ask = useCallback(async () => {
    if (!query) return null
    // A reload (a check finished) brings back as many jobs as you had opened; another search starts at the first page.
    const open = shown.current.query === query ? shown.current.count : 0
    return { query, page: await api.postings({ ...query, limit: Math.min(MOST, Math.max(PAGE, open)) }) }
  }, [query])
  const { data: held, setData: setHeld, reload } = useLoad(ask)
  useEffect(() => {
    shown.current = { query: held?.query ?? null, count: held?.page.items.length ?? 0 }
  }, [held])

  // Another tab's jobs are never shown under this one, not even for the moment until its own arrive.
  const page = held && held.query.status === query?.status && held.query.group === query.group ? held.page : null

  const more = async () => {
    if (!page || !held || loadingMore) return
    setLoadingMore(true)
    try {
      const next = await api.postings({ ...held.query, offset: page.items.length, limit: PAGE })
      setHeld((h) => {
        if (!h || h.query !== held.query) return h // you've searched for something else meanwhile
        const have = new Set(h.page.items.map((p) => p.id)) // a check can move jobs from one page to the next
        return { query: h.query, page: { ...next, items: [...h.page.items, ...next.items.filter((p) => !have.has(p.id))] } }
      })
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setLoadingMore(false)
    }
  }

  const change = (p: Posting) =>
    setHeld((h) => h && { ...h, page: { ...h.page, items: h.page.items.map((x) => (x.id === p.id ? p : x)) } })

  const drop = (p: Posting) =>
    setHeld((h) => {
      if (!h || h.query.status !== query?.status) return h // it was on the tab you've left since
      const { counts, items, total, waiting, reviewed_below } = h.page
      const left = items.filter((x) => x.id !== p.id)
      const mine = left.length < items.length
      const unreviewed = p.ai_score === null && !p.over_level // which of the groups below the minimum score it was in, if not here
      return {
        ...h,
        page: {
          items: left,
          total: total - (mine ? 1 : 0),
          counts: { ...counts, all: counts.all - 1, [p.origin]: counts[p.origin] - 1 },
          waiting: waiting - (!mine && unreviewed ? 1 : 0),
          reviewed_below: reviewed_below - (!mine && !unreviewed ? 1 : 0),
        },
      }
    })

  return { page, loadingMore, more, reload, change, drop }
}
