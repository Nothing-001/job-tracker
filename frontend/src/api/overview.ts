// The numbers around the pages, each page's in one small answer: they're asked for with every page you open.
import { get } from './client'
import type { RoundType } from './labels'

/** Beside the menu. */
export interface SidebarNumbers {
  jobs: number // what Discover opens with
  outreach: number // emails worth writing
  alerts: number // problems that need you
  ai_ready: boolean
  ai_detail: string
  gmail_configured: boolean
  inboxes: { email: string; status: string; last_error: string | null; last_synced_at: string | null }[]
}
/** Above the board. */
export interface BoardNumbers {
  matches: number // what Discover opens with
  updates: number // emails about your applications in the last 7 days
  next: { application_id: number; company: string; title: string | null; round_type: RoundType; scheduled_at: string } | null
}
/** At the top of Discover. */
export interface DiscoverNumbers {
  planned: number // the sources a check reads
  last_checked: string | null
  checking: boolean
  ai: boolean // the AI can review jobs
  ai_per_run: number
  google: boolean // a job can be looked up on Google
  min_score: number // where its two sliders start: your settings
  min_pay: number
}

export const overviewApi = {
  sidebarNumbers: () => get<SidebarNumbers>('/api/overview/sidebar'),
  boardNumbers: () => get<BoardNumbers>('/api/overview/board'),
  discoverNumbers: () => get<DiscoverNumbers>('/api/overview/discover'),
}
