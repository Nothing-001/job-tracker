// Settings: finding a page, what's saved stays saved, what isn't is asked about, and what the server says is what's shown.
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { SETTINGS, api, logIn } from './helpers'

const menu = (page: Page) => page.getByRole('navigation', { name: 'Settings' })
const open = (page: Page, name: string) => menu(page).getByRole('link', { name }).click()
const save = async (page: Page) => {
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText(/^Saved/).last()).toBeVisible()
  await expect(page.locator('.save-bar')).toHaveCount(0)
}

test('settings keep what you saved when you open another page', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=profile')
  const city = page.getByLabel('City', { exact: true })
  await city.fill('Pune')
  await save(page)
  await open(page, 'Saved answers')
  await page.getByPlaceholder('Question').fill('Why us?')
  await page.getByPlaceholder('Your answer').fill('The work.')
  await save(page)
  await open(page, 'Your details')
  await expect(city).toHaveValue('Pune') // it went back to what the page had loaded, and saving again put that back
  await open(page, 'Saved answers')
  await expect(page.getByPlaceholder('Question')).toHaveValue('Why us?')
})

test('saving a page leaves alone what another page changed', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=search')
  await page.getByLabel('Hide jobs older than (days)').fill('60')
  await page.getByLabel("Lowest pay you'd accept (lakhs a year)").fill('7.5')
  await api(page, 'PUT', '/api/notifications/settings', { matches: false, digest: false, ghost_after_days: 0 }) // say, on the phone
  await save(page)
  const { preferences } = await api(page, 'GET', '/api/settings')
  expect(preferences).toMatchObject({ max_age_days: 60, least_pay: 7.5, notify_matches: false, notify_digest: false, ghost_after_days: 0 })
})

test('a page asks before it lets go of what you changed, and only then', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings')
  await open(page, 'Job boards and alerts')
  const hn = page.getByRole('switch', { name: 'Hacker News' })
  const question = page.getByRole('alertdialog', { name: 'Leave without saving?' })
  await hn.uncheck()
  const ways = [
    () => open(page, 'Companies'),
    () => page.getByRole('link', { name: 'Discover' }).click(),
    () => page.evaluate(() => history.back()),
  ]
  for (const leave of ways) {
    await leave()
    await question.getByRole('button', { name: 'Cancel' }).click()
    await expect(page).toHaveURL(/tab=boards$/)
    await expect(hn).not.toBeChecked()
  }
  await page.getByRole('button', { name: 'Discard' }).click()
  await expect(hn).toBeChecked()
  await open(page, 'Companies') // nothing to lose, so no question
  await expect(page.getByRole('heading', { name: 'Companies', exact: true })).toBeVisible()

  await open(page, 'Job boards and alerts')
  await hn.uncheck()
  await open(page, 'Companies')
  await question.getByRole('button', { name: 'Leave' }).click()
  await expect(page).toHaveURL(/tab=companies$/)
  expect((await api(page, 'GET', '/api/settings')).preferences.use_hn).toBe(true)
})

test('on a phone, settings are a menu, and a page leads back to it', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 })
  await logIn(page)
  await page.goto('/settings')
  await expect(menu(page).getByRole('link')).toHaveCount(SETTINGS.length)
  await expect(page.getByLabel('Roles')).toBeHidden()
  await open(page, 'What to look for')
  await expect(page.getByLabel('Roles')).toBeVisible()
  await expect(menu(page)).toBeHidden()
  await page.locator('.settings-page').getByRole('link', { name: 'Settings' }).click()
  await expect(menu(page)).toBeVisible()
})

test('what you type in a list stays as you typed it, and a company can be ticked again', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=companies')
  const links = page.getByLabel('Links or company names')
  await links.pressSequentially('acme\nrazor')
  await expect(links).toBeFocused()
  await expect(links).toHaveValue('acme\nrazor')
  await page.getByRole('button', { name: 'Discard' }).click()
  await expect(links).toHaveValue('')

  await page.getByRole('button', { name: 'Big tech' }).click()
  const first = page.locator('.company-grid').getByRole('checkbox').first()
  await first.uncheck()
  await expect(page.locator('.save-bar')).toBeVisible()
  await first.check()
  await expect(page.locator('.save-bar')).toHaveCount(0) // as it was, so there's nothing to save
})

test('settings lists every search source that needs a key, from the server', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=boards')
  await expect(page.getByRole('switch', { name: 'Jobicy (remote jobs)' })).toBeChecked()
  await page.getByText('more boards you can set up with a key').click()
  const board = (name: string) => page.locator('details p', { hasText: name })
  await expect(board('SerpApi (Google Jobs)')).toContainText('SERPAPI_API_KEY')
  await expect(board('Apify: company careers sites')).toContainText('paid per job')

  await api(page, 'PUT', '/api/settings/preferences', { remote_ok: false })
  await page.reload()
  await page.getByText('for remote jobs, not used because you leave remote jobs out').click()
  await expect(page.locator('details').getByRole('switch', { name: 'Jobicy (remote jobs)' })).toBeChecked()
  await api(page, 'PUT', '/api/settings/preferences', { remote_ok: true })
})
