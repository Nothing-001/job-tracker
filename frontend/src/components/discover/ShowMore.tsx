import { Spinner } from '../ui'
import { PAGE } from './useJobPages'
import type { JobPages } from './useJobPages'

/** The next page of a list, when there is one. */
export function ShowMore({ list }: { list: JobPages }) {
  const left = list.page ? list.page.total - list.page.items.length : 0
  if (left <= 0) return null
  return (
    <button className="show-more" onClick={list.more} disabled={list.loadingMore}>
      {list.loadingMore && <Spinner />} Show {Math.min(PAGE, left)} more <span className="muted">({left} left)</span>
    </button>
  )
}
