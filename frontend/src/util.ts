// Date helpers. Dates from the API are 'YYYY-MM-DD'. Times come without a zone and are one of two things: a time you
// typed in or your computer's own clock (a round, a backup), shown as it is by fmtDateTime; or when something happened,
// which the server keeps in UTC (a sync, an email), shown in your own time by fmtUtc and ago. Read a UTC one as it is
// and it's hours off, 5.5 in India.

export const daysUntil = (iso: string) => {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  const target = new Date(y, m - 1, d)
  const now = new Date()
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  return Math.round((target.getTime() - today.getTime()) / 86_400_000)
}

export const fmtDate = (iso: string | null) => {
  if (!iso) return '—'
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' })
}

const dateTime = (d: Date) => d.toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })

/** A time you typed in, or this computer's own: "23 Dec, 4:30 pm". */
export const fmtDateTime = (iso: string | null) => (iso ? dateTime(new Date(iso)) : '—')

/** When something happened on the server, as milliseconds. */
export const utcTime = (iso: string) => new Date(/(?:Z|[+-]\d\d:\d\d)$/.test(iso) ? iso : `${iso}Z`).getTime()

/** When something happened on the server, in your own time. */
export const fmtUtc = (iso: string | null) => (iso ? dateTime(new Date(utcTime(iso))) : '—')

/** How long ago something happened on the server: "just now", "4 min ago", "3 h ago", "2 d ago". */
export const ago = (iso: string) => {
  const min = Math.max(0, Math.round((Date.now() - utcTime(iso)) / 60_000))
  return min < 1 ? 'just now' : min < 60 ? `${min} min ago` : min < 48 * 60 ? `${Math.round(min / 60)} h ago` : `${Math.round(min / 1440)} d ago`
}

export const relDays = (n: number) => (n === 0 ? 'today' : n === 1 ? 'tomorrow' : n === -1 ? 'yesterday' : n > 0 ? `in ${n}d` : `${-n}d ago`)

// <input type="datetime-local"> wants 'YYYY-MM-DDTHH:mm'.
export const toLocalInput = (iso: string | null) => (iso ? iso.slice(0, 16) : '')

// Guess an extension from the resume source so a LaTeX resume downloads as .tex.
export const resumeExt = (text: string) =>
  /\\documentclass|\\begin\{document\}/.test(text) ? 'tex' : /^#|\n#{1,3} /.test(text) ? 'md' : 'txt'

// Only http(s) URLs become clickable links. The API already rejects anything else; this is a second guard. Links use
// it through ExternalLink (components/ExternalLink.tsx) and buttons through openExternal; `npm run lint` checks.
export const safeHref = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : undefined)

// Open another site in a new tab, if the address is http(s).
export const openExternal = (url: string | null | undefined) => {
  const href = safeHref(url)
  if (href) window.open(href, '_blank', 'noopener,noreferrer')
}

// ---------------------------------------------------------------- pay
const SYMBOL: Record<string, string> = { INR: '₹', USD: '$', EUR: '€', GBP: '£', SGD: 'S$' }

const trim = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1).replace(/\.0$/, ''))

/** "₹18–24 LPA", "₹40k–60k/month", "$120k–150k/yr", "up to ₹25 LPA". */
export function formatPay(p: { min: number | null; max: number | null; currency: string; period: string }): string {
  const sym = SYMBOL[p.currency] ?? `${p.currency} `
  const lakhs = p.currency === 'INR' && p.period === 'year'
  const one = (v: number) => {
    if (lakhs) return trim(Math.round(v / 10_000) / 10)
    if (v >= 100_000 && p.currency === 'INR') return `${trim(Math.round(v / 10_000) / 10)}L`
    if (v >= 1_000_000) return `${trim(Math.round(v / 100_000) / 10)}M`
    if (v >= 1000) return `${trim(Math.round(v / 100) / 10)}k`
    return trim(v)
  }
  const range = p.min === null || p.min === p.max ? one(p.max ?? p.min ?? 0) : `${one(p.min)}–${one(p.max ?? p.min)}`
  const unit = lakhs ? ' LPA' : p.period === 'year' ? '/yr' : p.period === 'hour' ? '/hr' : `/${p.period}`
  return `${p.min === null ? 'up to ' : ''}${sym}${range}${unit}`
}

/** The names this computer has for itself: the app opened on the laptop it runs on. */
export const LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]']
export const onLaptop = () => LOCAL_HOSTS.includes(window.location.hostname)
