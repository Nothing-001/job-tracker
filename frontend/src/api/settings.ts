import { get, put } from './client'

export interface Profile {
  first_name: string
  last_name: string
  email: string
  phone: string
  city: string
  country: string
  linkedin_url: string
  github_url: string
  portfolio_url: string
  college: string
  degree: string
  major: string
  graduation_year: string
  cgpa: string
  current_company: string
  current_title: string
  experience_years: string
  notice_period: string
  current_ctc: string
  expected_ctc: string
  work_authorized: boolean | null
  needs_sponsorship: boolean | null
  willing_to_relocate: boolean | null
  how_heard: string
  about: string // what else is true about you, for the AI
}
export interface SavedAnswer {
  question: string
  answer: string
}
export interface Preferences {
  roles: string[]
  locations: string[]
  remote_ok: boolean
  level: 'intern' | 'fresher' | 'junior' | 'any'
  hide_over_level: boolean // leave out jobs that ask for more experience than the level
  exclude_keywords: string[]
  max_age_days: number
  companies: string[]
  career_sites: string[]
  use_adzuna: boolean
  use_jooble: boolean
  use_jsearch: boolean
  use_serpapi: boolean
  use_himalayas: boolean
  use_hn: boolean
  use_apify: boolean
  use_remoteok: boolean
  use_jobicy: boolean
  use_wwr: boolean
  use_arbeitnow: boolean
  rss_feeds: string[]
  min_score: number
  ai_per_run: number
  auto_discover: boolean
  ranker: 'keywords' | 'meaning' | 'learned'
  notify_matches: boolean
  notify_alerts: boolean
  notify_digest: boolean
  notify_alert_setup: boolean
  digest_hour: number
  time_zone: string
  ghost_after_days: number
}
export interface SettingsData {
  profile: Profile
  answers: SavedAnswer[]
  preferences: Preferences
  is_owner: boolean
  features: { gmail: boolean; google_check: boolean; autofill: boolean; scheduler: boolean }
  keyed_sources: KeyedSource[]
}
/** A search API that needs a key in backend/.env, and whether it has one. */
export interface KeyedSource {
  id: string
  name: string
  ready: boolean
  /** what it finds, and how much of its plan the checks use */
  about: string
  /** where its key comes from, and where it goes */
  key_from: string
}

export const settingsApi = {
  settings: () => get<SettingsData>('/api/settings'),
  saveProfile: (p: Profile) => put<Profile>('/api/settings/profile', p),
  saveAnswers: (items: SavedAnswer[]) => put<SavedAnswer[]>('/api/settings/answers', { items }),
  /** Send only what changed: fields left out keep their saved values, which another page or device may have set. */
  savePreferences: (p: Partial<Preferences>) => put<Preferences>('/api/settings/preferences', p),
}
