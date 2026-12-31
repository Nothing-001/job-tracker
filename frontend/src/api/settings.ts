import { get, put } from './client'

export interface Profile {
  first_name: string
  last_name: string
  email: string
  phone: string
  street: string
  city: string
  state: string
  postal_code: string
  country: string
  citizenship: string // a country
  gender: '' | 'Male' | 'Female' | 'Other' // this and the next go only into a form that insists on them
  birth_date: string // 2005-03-04, or ''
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
  hide_internships: boolean // leave out internships
  exclude_keywords: string[]
  max_age_days: number
  least_pay: number // the lowest you'd accept, in lakhs a year; 0 = any
  min_pay: number // where Discover's Min pay slider starts, the same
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
}

export const settingsApi = {
  settings: () => get<SettingsData>('/api/settings'),
  /** This and savePreferences: send only what changed. Fields left out keep their saved values, which another page may have set. */
  saveProfile: (p: Partial<Profile>) => put<Profile>('/api/settings/profile', p),
  saveAnswers: (items: SavedAnswer[]) => put<SavedAnswer[]>('/api/settings/answers', { items }),
  savePreferences: (p: Partial<Preferences>) => put<Preferences>('/api/settings/preferences', p),
}
