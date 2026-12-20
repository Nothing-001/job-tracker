import type { ReactNode } from 'react'
import { safeHref } from '../util'

// Only what the no-link fallback keeps too, so a prop can't silently vanish when the address is missing.
type Props = {
  href: string | null | undefined
  children: ReactNode
  className?: string
  title?: string
}

/**
 * A link to another site, opened in a new tab. Every link to another site goes through here (or openExternal in
 * util.ts), and `npm run lint` fails on any other: only http(s) addresses become links. Anything else, or no
 * address, shows the same content without a link.
 */
export function ExternalLink({ href, children, className, title }: Props) {
  const url = safeHref(href)
  if (!url) return <span className={className} title={title}>{children}</span>
  return (
    <a className={className} title={title} href={url} target="_blank" rel="noreferrer noopener">
      {children}
    </a>
  )
}
