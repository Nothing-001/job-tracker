// Names the whole app shares: the pipeline's statuses, role and round kinds, and their labels.

export const STATUSES = [
  'wishlist',
  'applied',
  'oa',
  'interviewing',
  'offer',
  'rejected',
  'withdrawn',
  'ghosted',
] as const
export type Status = (typeof STATUSES)[number]

export const ROLE_TYPES = ['sde', 'ds', 'ml', 'embedded', 'other'] as const
export type RoleType = (typeof ROLE_TYPES)[number]

export const ROUND_TYPES = [
  'oa',
  'dsa',
  'cs_fundamentals',
  'system_design',
  'project_deep_dive',
  'ml_theory',
  'behavioral',
  'hr',
  'managerial',
  'other',
] as const
export type RoundType = (typeof ROUND_TYPES)[number]

export const OUTCOMES = ['pending', 'cleared', 'failed'] as const
export type Outcome = (typeof OUTCOMES)[number]

export const SOURCES = [
  'linkedin',
  'naukri',
  'company_site',
  'workday',
  'greenhouse',
  'lever',
  'wellfound',
  'instahyre',
  'unstop',
  'referral',
  'campus',
  'ps2',
  'email',
  'discover',
  'other',
]

export const LABELS: Record<string, string> = {
  wishlist: 'Wishlist',
  applied: 'Applied',
  oa: 'OA',
  interviewing: 'Interviewing',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrawn: 'Withdrawn',
  ghosted: 'Ghosted',
  sde: 'SDE',
  ds: 'Data Science',
  ml: 'ML / AI',
  embedded: 'Embedded / Firmware',
  other: 'Other',
  dsa: 'DSA',
  cs_fundamentals: 'CS fundamentals',
  system_design: 'System design',
  project_deep_dive: 'Project deep-dive',
  ml_theory: 'ML theory',
  behavioral: 'Behavioral',
  hr: 'HR',
  managerial: 'Managerial',
  pending: 'Pending',
  cleared: 'Cleared',
  failed: 'Failed',
  linkedin: 'LinkedIn',
  naukri: 'Naukri',
  company_site: 'Company site',
  workday: 'Workday',
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  wellfound: 'Wellfound',
  instahyre: 'Instahyre',
  unstop: 'Unstop',
  referral: 'Referral',
  campus: 'Campus',
  ps2: 'PS-II',
  email: 'Email',
  discover: 'Discover',
  adzuna: 'Adzuna',
  manual: 'Imported',
  application_received: 'Application received',
  oa_invite: 'Assessment',
  interview_invite: 'Interview',
  rejection: 'Rejection',
  job_alert: 'Job alert',
  recruiter: 'Recruiter',
  follow_up: 'Follow-up',
  thank_you: 'Thank-you',
  referral_request: 'Referral request',
  reply: 'Reply',
  custom: 'Custom',
  alumni: 'Alumni',
  hiring_manager: 'Hiring manager',
}
export const label = (k: string | null | undefined) => (k ? (LABELS[k] ?? k) : '—')
