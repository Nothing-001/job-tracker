// Date helpers. Dates from the API are 'YYYY-MM-DD'; datetimes are naive local ISO strings.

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

export const fmtDateTime = (iso: string | null) =>
  iso
    ? new Date(iso).toLocaleString(undefined, {
        day: 'numeric',
        month: 'short',
        hour: 'numeric',
        minute: '2-digit',
      })
    : '—'

/** "just now", "4 min ago", "3 h ago", "2 d ago". */
export const ago = (iso: string) => {
  const min = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60_000))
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
// Rough rates, only to order postings in different currencies when sorting by pay.
const TO_INR: Record<string, number> = { INR: 1, USD: 85, EUR: 92, GBP: 108, SGD: 64, AED: 23 }
const PER_YEAR: Record<string, number> = { year: 1, month: 12, week: 52, day: 260, hour: 2080 }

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

/** Yearly pay in rupees (roughly), for sorting; 0 when unknown. */
export function annualInr(p: { min: number | null; max: number | null; currency: string; period: string } | null): number {
  if (!p) return 0
  const mid = p.min === null ? (p.max ?? 0) : (p.min + (p.max ?? p.min)) / 2
  return mid * (PER_YEAR[p.period] ?? 1) * (TO_INR[p.currency] ?? 0)
}
