// Where jobs come from: how each source did on the last check, and every source there is (Discover → Sources).
import { get, post } from './client'
import type { Preferences } from './settings'

export interface SourceReport {
  token: string
  label: string
  company_id: string | null
  ok: boolean
  fetched: number
  kept: number
  error: string | null
  seconds: number
  resolved: string | null
  /** Left out on purpose: 'robots' (the site asks automated tools not to read it) or 'no_feed' (no public job feed). */
  skipped: SkipReason | null
  /** Read only in part (e.g. rate-limited after the first pages): what happened. */
  note: string | null
  /** No connection, or connected and no answer. */
  unreachable: boolean
  /** Openings left out, by reason (keys of SourcesData.drop_reasons). */
  dropped: Record<string, number>
}
export type SkipReason = 'robots' | 'no_feed'
export interface SourceStatus {
  token: string
  platform: string
  /** Which of the company's boards this is (a Workday site name), for companies with several. */
  board: string
  careers_url: string | null
  ok: boolean | null
  fetched: number | null
  kept: number | null
  error: string | null
  skipped: SkipReason | null
  resolved: string | null
  note: string | null
  /** No connection, or connected and no answer. */
  unreachable: boolean
  dropped: Record<string, number>
}
export interface CatalogCompany {
  id: string
  name: string
  group: string
  hubs: string[]
  automatic: boolean
  portal: string | null
  note: string
  default: boolean
  selected: boolean
  new: boolean
  sources: SourceStatus[]
}
/** The search APIs and feeds, by the name of their switch: use_adzuna is adzuna's. */
export type BoardId = keyof Preferences extends infer K ? (K extends `use_${infer Id}` ? Id : never) : never
export interface BoardStatus {
  id: BoardId
  name: string
  enabled: boolean
  configured: boolean
  /** what it finds, and how much of its plan the checks use */
  about: string
  /** where its key comes from, and where it goes; empty when it needs none */
  key_from: string
  /** only read when remote roles are allowed */
  remote_only: boolean
  ok: boolean | null
  fetched: number | null
  kept: number | null
  error: string | null
  dropped: Record<string, number>
}
export type RegistryStatus =
  | 'working' | 'partial' | 'failing' | 'blocked' | 'waiting' | 'off' | 'needs_key' | 'remote_off' | 'alerts' | 'unsupported'
/** One source in the registry: read or not, with why, and how it has done. */
export interface RegistryEntry {
  id: string
  name: string
  group: string
  method: string
  cost: string
  restrictions: string
  reason: string
  url: string | null
  status: RegistryStatus
  detail: string
  /** how many of your selected sources use it (companies on a platform, for hiring platforms) */
  sources: number
  /** jobs it found first */
  jobs: number
  /** jobs found first elsewhere that it also listed */
  also_listed: number
  last_ok_at: string | null
  last_error: string | null
  /** failed share of the recent checks, 0..1; null before any check */
  error_rate: number | null
  checks: number
}
export interface SourceRegistry {
  groups: Record<string, string>
  statuses: Record<RegistryStatus, string>
  entries: RegistryEntry[]
}
export interface SourcesData {
  groups: { id: string; name: string }[]
  companies: CatalogCompany[]
  custom: (SourceStatus & { label: string })[]
  boards: BoardStatus[]
  feeds: { url: string; ok: boolean | null; fetched: number | null; kept: number | null; error: string | null; skipped: SkipReason | null }[]
  alerts: { id: string; name: string; setup_url: string; emails: number; jobs: number; last_email: string | null }[]
  last_run: {
    ran_at: string
    seconds: number
    fetched: number
    added: number
    ai_scored: number
    /** Jobs taken down since the check before, ones listed again, ones looked up one by one, and alert jobs matched
     * to the same job on the company's own site. */
    closing: {
      closed: number
      reopened: number
      looked_up: number
      waiting: number // lookups put off: their site is refusing the app for now (a bot check or a cool-down)
      twins: number
      held: string[] // sources whose check would have closed too many jobs at once
      suspect: string[] // sources that listed under half as many jobs as the time before
      /** what each platform's lookups answered, e.g. { workday: { open: 3, gone: 1, unclear: 2 } } */
      answers: Record<string, { open?: number; gone?: number; unclear?: number }>
    }
    /** Sources read; companies with no public feed or that opted out aren't counted as read or failed. */
    read: number
    no_feed: number
    opted_out: number
    failed: number
    /** of the failed: sources that answered with a bot check (Cloudflare's "Just a moment..." page) */
    bot_checks: number
  } | null
  planned: number
  /** What each reason an opening was left out means, e.g. location → "somewhere else". */
  drop_reasons: Record<string, string>
}
export interface SourceCheck {
  token: string
  resolved: string | null
  platform: string
  company: string | null
  careers_url: string | null
  fetched: number
  in_india: number
  sample: { title: string; location: string | null }[]
}

export const sourcesApi = {
  jobSources: () => get<SourcesData>('/api/jobs/sources'),
  sourceRegistry: () => get<SourceRegistry>('/api/jobs/sources/registry'),
  checkSource: (source: string) => post<SourceCheck>('/api/jobs/sources/check', { source }),
}

const leftOut = (c: CatalogCompany, why: SkipReason) => c.sources.length > 0 && c.sources.every((s) => s.skipped === why)
/** Its platform turned out to have no public feed, so it's checked by hand, like a company with its own portal. */
export const noFeed = (c: CatalogCompany) => leftOut(c, 'no_feed')
/** Its careers site asks automated tools not to read it. */
export const optedOut = (c: CatalogCompany) => leftOut(c, 'robots')
/** Its careers site couldn't be read on the last check. */
export const failing = (c: CatalogCompany) => c.sources.some((s) => s.ok === false && !s.skipped)
