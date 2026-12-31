// Small things the pages share: dates, words, links, files and pay.

// ---------------------------------------------------------------- dates
// Dates from the API are 'YYYY-MM-DD'. Times come without a zone and are one of two things: a time you
// typed in or your computer's own clock (a round, a backup), shown as it is by fmtDateTime; or when something happened,
// which the server keeps in UTC (a sync, an email), shown in your own time by fmtUtc and ago. Read a UTC one as it is
// and it's hours off, 5.5 in India.

/** The day a date from the API is, or the one some days later. */
export const dayOf = (iso: string, later = 0) => {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number)
  return new Date(y, m - 1, d + later)
}

export const daysUntil = (iso: string) => Math.round((dayOf(iso).getTime() - new Date().setHours(0, 0, 0, 0)) / 86_400_000)

export const fmtDate = (iso: string | null) =>
  iso ? dayOf(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: 'numeric' }) : '—'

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

/** A moment on this computer's own clock, written as the API writes them: "2026-12-23T16:30:00". */
export const localIso = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 19)

export const timeZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || ''

// ---------------------------------------------------------------- words, files and links
/** "1 job", "3 jobs"; "2 replies" with its own plural. */
export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** Between the parts of a detail line. The no-break space keeps each dot at the end of a line when the text wraps on a
 * phone, never at the start of the next one. */
export const SEP = '\u00a0· '

/** What's there, said in one line: joined(['3 failed', '', 0 && '…'], 'all of them') is "3 failed". */
export const joined = (parts: (string | false | 0 | null | undefined)[], otherwise = '') => parts.filter(Boolean).join(' · ') || otherwise

/** What to know before you type anything into a form that only a listing says is the company's. */
export const unprovenForm = (company: string | null) =>
  `The form for this job was found through a page or an email that only lists it. Anybody can make such a form, so check that it's ${
    company ? `${company}'s` : "the company's"} before you type anything into it.`

/** A name as part of a file name. */
export const fileName = (name: string) => name.replace(/\W+/g, '-')

/** Whether a resume's text is LaTeX, and the extension it's downloaded with. */
export const isLatex = (text: string | null) => !!text && /\\documentclass|\\begin\{document\}/.test(text)
export const resumeExt = (text: string) => (isLatex(text) ? 'tex' : /^#|\n#{1,3} /.test(text) ? 'md' : 'txt')
/** Whether a resume version has a PDF to send: one you attached, or one the server makes from its text. */
export const hasPdf = (r: { pdf_path: string | null; content: string | null }) => !!r.pdf_path || (!!r.content?.trim() && !isLatex(r.content))

/** Something this browser remembers, until you close the tab or for good, where it may (a private window can refuse). */
export const remembered = (key: string, where: 'localStorage' | 'sessionStorage' = 'localStorage') => ({
  get: () => {
    try {
      return window[where].getItem(key)
    } catch {
      return null
    }
  },
  set: (value: string | null) => {
    try {
      if (value === null) window[where].removeItem(key)
      else window[where].setItem(key, value)
    } catch {
      /* not remembered: it still holds until the page is closed */
    }
  },
})

/** Download something the page holds. */
export const saveAs = (what: Blob, filename: string) => {
  const url = URL.createObjectURL(what)
  Object.assign(document.createElement('a'), { href: url, download: filename }).click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// Only http(s) URLs become clickable links. The API already rejects anything else; this is a second guard. Links use
// it through ExternalLink (components/ExternalLink.tsx) and buttons through openExternal; `npm run lint` checks.
export const safeHref = (url: string | null | undefined) => (url && /^https?:\/\//i.test(url) ? url : undefined)

// Open another site in a new tab, if the address is http(s).
export const openExternal = (url: string | null | undefined) => {
  const href = safeHref(url)
  if (href) window.open(href, '_blank', 'noopener,noreferrer')
}

/** The site a link leads to: "careers.cisco.com". */
export const siteOf = (url: string) => new URL(url).hostname.replace(/^www\./, '')

/** The names this computer has for itself: the app opened on the laptop it runs on. */
export const LOCAL_HOSTS = ['localhost', '127.0.0.1', '[::1]']
export const onLaptop = () => LOCAL_HOSTS.includes(window.location.hostname)

// ---------------------------------------------------------------- pay
const SYMBOL: Record<string, string> = { INR: '₹', USD: '$', EUR: '€', GBP: '£', SGD: 'S$' }

const trim = (n: number) => (Number.isInteger(n) ? String(n) : n.toFixed(1).replace(/\.0$/, ''))

/** "₹18–24 LPA", "₹40k–60k/month", "$120k–150k/yr", "up to ₹25 LPA". Notifications say it the same way (in_short in pay.py). */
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
