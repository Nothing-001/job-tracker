// Settings: what's saved stays saved, and what the server says is what's shown.
import { expect, test } from '@playwright/test'
import { logIn } from './helpers'

test('settings keep what you saved when you switch tabs', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=profile')
  const city = page.getByLabel('City', { exact: true })
  await city.fill('Pune')
  await page.getByRole('button', { name: 'Save profile' }).click()
  await expect(page.getByText('Profile saved')).toBeVisible()
  await page.getByRole('tab', { name: 'Saved answers' }).click()
  await page.getByPlaceholder('Question').fill('Why us?')
  await page.getByPlaceholder('Your answer').fill('The work.')
  await page.getByRole('button', { name: 'Save answers' }).click()
  await expect(page.getByText('Answers saved')).toBeVisible()
  await page.getByRole('tab', { name: 'Profile' }).click()
  await expect(city).toHaveValue('Pune') // it went back to what the page had loaded, and saving again put that back
  await page.getByRole('tab', { name: 'Saved answers' }).click()
  await expect(page.getByPlaceholder('Question')).toHaveValue('Why us?')
})

test('saving Job search leaves alone what another page changed', async ({ page }) => {
  await logIn(page)
  const api = async (method: string, path: string, data?: unknown) => {
    const token = await page.evaluate(() => localStorage.getItem('jt_token'))
    const res = await page.request.fetch(path, { method, data, headers: { Authorization: `Bearer ${token}` } })
    expect(res.ok()).toBeTruthy()
    return res.json()
  }
  await page.goto('/settings?tab=search')
  await page.getByLabel('Ignore postings older than (days)').fill('60')
  await api('PUT', '/api/notifications/settings', { matches: false, digest: false, ghost_after_days: 0 }) // say, on the phone
  await page.getByRole('button', { name: 'Save job search' }).click()
  await expect(page.getByText(/^Job search saved/)).toBeVisible()
  const { preferences } = await api('GET', '/api/settings')
  expect(preferences).toMatchObject({ max_age_days: 60, notify_matches: false, notify_digest: false, ghost_after_days: 0 })
})

test('settings lists every search source that needs a key, from the server', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=connections')
  const row = (name: string) => page.locator('.setting-row', { hasText: name })
  await expect(row('SerpApi (Google Jobs)')).toContainText('Not set up')
  await expect(row('SerpApi (Google Jobs)')).toContainText('SERPAPI_API_KEY')
  await expect(row('Apify: company careers sites')).toContainText('paid per job')
  await page.goto('/settings?tab=search')
  const remote = page.locator('label.setting-row', { hasText: 'Jobicy (remote jobs)' })
  await expect(remote).toContainText('Only used when remote roles are allowed.')
  await expect(remote.getByRole('checkbox')).toBeChecked()
})
