// What the tests share: the account the throwaway server starts with (backend/e2e_server.py), and signing in to it.
import { expect } from '@playwright/test'
import type { Page } from '@playwright/test'

export const EMAIL = 'e2e@example.com'
export const PASSWORD = 'E2e-test-password-1'
export const SETTINGS = ['search', 'companies', 'boards', 'profile', 'facts', 'answers', 'gmail', 'phone', 'status', 'account']
export const PAGES = [
  '/', '/discover', '/inbox', '/outreach', '/upcoming', '/analytics', '/resumes', '/settings', ...SETTINGS.map((tab) => `/settings?tab=${tab}`),
]

/** Ask the server directly, as the account that's signed in: say, what another device did meanwhile. */
export async function api(page: Page, method: string, path: string, data?: unknown) {
  const token = await page.evaluate(() => localStorage.getItem('jt_token'))
  const res = await page.request.fetch(path, { method, data, headers: { Authorization: `Bearer ${token}` } })
  expect(res.ok()).toBeTruthy()
  return res.json()
}

/** Hold an answer back until the page is up, as a slow connection does. */
export const late = (page: Page, address: string) =>
  page.route(address, async (route) => {
    await new Promise((r) => setTimeout(r, 600))
    await route.continue()
  })

export async function logIn(page: Page) {
  await page.goto('/')
  await page.locator('input[type="email"]').fill(EMAIL)
  await page.locator('input[type="password"]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
}
