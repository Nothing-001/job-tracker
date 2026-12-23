// Thin typed client for the FastAPI backend, one file per area. `api.<call>()` and every type are imported
// from here, as `import { api } from '../api'`.

import { aiApi } from './ai'
import { applicationsApi } from './applications'
import { authApi } from './auth'
import { autofillApi } from './autofill'
import { gmailApi } from './gmail'
import { jobsApi } from './jobs'
import { notificationsApi } from './notifications'
import { outreachApi } from './outreach'
import { overviewApi } from './overview'
import { rankingApi } from './ranking'
import { resumesApi } from './resumes'
import { settingsApi } from './settings'
import { sourcesApi } from './sources'

export * from './ai'
export * from './applications'
export * from './auth'
export * from './autofill'
export { ApiError, setUnauthorizedHandler, tokenStore } from './client'
export * from './gmail'
export * from './jobs'
export * from './labels'
export * from './notifications'
export * from './outreach'
export * from './overview'
export * from './ranking'
export * from './resumes'
export * from './settings'
export * from './sources'

export const api = {
  ...authApi,
  ...applicationsApi,
  ...resumesApi,
  ...aiApi,
  ...settingsApi,
  ...gmailApi,
  ...jobsApi,
  ...sourcesApi,
  ...rankingApi,
  ...outreachApi,
  ...overviewApi,
  ...autofillApi,
  ...notificationsApi,
}
