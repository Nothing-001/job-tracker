// What the tests share: the account the throwaway server starts with (backend/e2e_server.py), and signing in to it.
import { expect } from '@playwright/test'
import type { Page } from '@playwright/test'

export const EMAIL = 'e2e@example.com'
export const PASSWORD = 'E2e-test-password-1'
export const PAGES = ['/', '/discover', '/inbox', '/outreach', '/upcoming', '/analytics', '/resumes', '/settings?tab=connections']

export async function logIn(page: Page) {
  await page.goto('/')
  await page.locator('input[type="email"]').fill(EMAIL)
  await page.locator('input[type="password"]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
}
