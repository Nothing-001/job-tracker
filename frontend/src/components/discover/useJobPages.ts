// One group of jobs on a Discover tab, a page at a time. The server sorts, filters and counts (it sees every job); this
// keeps the pages you've opened, and follows what you do to a job in them.
import { useEffect } from 'react'
import { api } from '../../api'
import type { Posting, PostingPage, PostingQuery } from '../../api'
import { useAction, useLoad } from '../../hooks'
import { kept } from '../../kept'

export const PAGE = 50
const MOST = 500 // the most the server sends at once

/** A page of a tab without a job that has left it. */
function without(page: PostingPage, p: Posting): PostingPage {
  const { counts, items, total, waiting, reviewed_below } = page
  const left = items.filter((x) => x.id !== p.id)
  const mine = left.length < items.length
  const unreviewed = p.ai_score === null && !p.not_for_you // which of the groups below the minimum score it was in, if not here
  return {
    ...page,
    items: left,
    total: total - (mine ? 1 : 0),
    counts: { ...counts, all: counts.all - 1, [p.origin]: counts[p.origin] - 1 },
    waiting: waiting - (!mine && unreviewed ? 1 : 0),
    reviewed_below: reviewed_below - (!mine && !unreviewed ? 1 : 0),
  }
}

// What you've moved off a tab, and since when the server knows. A list that was asked for before still has the job there.
const moved = new Map<number, { p: Posting; tab: string; known: number }>()

/** Tell the server that a job leaves this tab. No list that's still on its way brings it back. */
export async function movingOff(p: Posting, tab: string, tell: () => Promise<boolean>): Promise<boolean> {
  moved.set(p.id, { p, tab, known: Infinity })
  const done = await tell()
  if (done) moved.set(p.id, { p, tab, known: Date.now() })
  else moved.delete(p.id)
  return done
}

async function ask(query: PostingQuery): Promise<PostingPage> {
  const asked = Date.now()
  const page = await api.postings(query)
  return [...moved.values()]
    .filter(({ p, tab, known }) => tab === query.status && known >= asked && page.items.some((x) => x.id === p.id))
    .reduce((rest, { p }) => without(rest, p), page)
}

// Asked again (a check finished, you come back to the page), a list brings back as many jobs as you had opened.
const opened = new Map<string, number>()
const jobs = kept('jobs', async (query: PostingQuery | null) => {
  const open = opened.get(JSON.stringify(query)) ?? 0
  return query && { query, page: await ask({ ...query, limit: Math.min(MOST, Math.max(PAGE, open)) }) }
})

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

/** query: what to list, or null for nothing. */
export function useJobPages(query: PostingQuery | null): JobPages {
  const { run, busy: loadingMore } = useAction()
  const { data: held, setData: setHeld, reload } = useLoad(jobs(query))
  useEffect(() => {
    if (held) opened.set(JSON.stringify(held.query), held.page.items.length)
  }, [held])

  // Another tab's jobs are never shown under this one, not even for the moment until its own arrive.
  const page = held && held.query.status === query?.status && held.query.group === query.group ? held.page : null

  const more = () => {
    if (!page || !held) return
    run(async () => {
      const next = await ask({ ...held.query, offset: page.items.length, limit: PAGE })
      setHeld((h) => {
        if (!h || h.query !== held.query) return h // you've searched for something else meanwhile
        const have = new Set(h.page.items.map((p) => p.id)) // a check can move jobs from one page to the next
        return { query: h.query, page: { ...next, items: [...h.page.items, ...next.items.filter((p) => !have.has(p.id))] } }
      })
    })
  }

  const change = (p: Posting) =>
    setHeld((h) => h && { ...h, page: { ...h.page, items: h.page.items.map((x) => (x.id === p.id ? p : x)) } })

  const drop = (p: Posting) =>
    setHeld((h) => (h && h.query.status === query?.status ? { ...h, page: without(h.page, p) } : h)) // else it was on the tab you've left since

  return { page, loadingMore, more, reload, change, drop }
}
