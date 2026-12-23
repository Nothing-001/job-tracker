// Words the whole app shares: the pipeline's statuses, role and round kinds, and what each is called on screen.

export const STATUSES = ['wishlist', 'applied', 'oa', 'interviewing', 'offer', 'rejected', 'withdrawn', 'ghosted'] as const
export type Status = (typeof STATUSES)[number]

export const ROLE_TYPES = ['sde', 'ds', 'ml', 'embedded', 'other'] as const
export type RoleType = (typeof ROLE_TYPES)[number]

export const ROUND_TYPES = [
  'oa', 'dsa', 'cs_fundamentals', 'system_design', 'project_deep_dive', 'ml_theory', 'behavioral', 'hr', 'managerial', 'other',
] as const
export type RoundType = (typeof ROUND_TYPES)[number]

export const OUTCOMES = ['pending', 'cleared', 'failed'] as const
export type Outcome = (typeof OUTCOMES)[number]

export const SOURCES = [
  'linkedin', 'naukri', 'company_site', 'workday', 'greenhouse', 'lever', 'wellfound', 'instahyre', 'unstop', 'referral', 'campus', 'ps2',
  'email', 'discover', 'other',
]

/** What isn't simply the word with a capital: "company_site" is "Company site". */
const NAMES: Record<string, string> = {
  oa: 'OA',
  sde: 'SDE',
  ds: 'Data Science',
  ml: 'ML / AI',
  embedded: 'Embedded / Firmware',
  dsa: 'DSA',
  cs_fundamentals: 'CS fundamentals',
  project_deep_dive: 'Project deep-dive',
  ml_theory: 'ML theory',
  hr: 'HR',
  linkedin: 'LinkedIn',
  ps2: 'PS-II',
  manual: 'Imported',
  oa_invite: 'Assessment',
  interview_invite: 'Interview',
  follow_up: 'Follow-up',
  thank_you: 'Thank-you',
}
export const label = (word: string | null | undefined) =>
  word ? (NAMES[word] ?? word[0].toUpperCase() + word.slice(1).replaceAll('_', ' ')) : '—'
