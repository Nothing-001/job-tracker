// Signing in, and the board.
import { expect, test } from '@playwright/test'
import { EMAIL, logIn } from './helpers'

test('a wrong password is refused, the right one signs in, and Log out signs out', async ({ page }) => {
  await page.goto('/')
  await page.locator('input[type="email"]').fill(EMAIL)
  await page.locator('input[type="password"]').fill('not-the-password')
  await page.getByRole('button', { name: 'Log in', exact: true }).click()
  await expect(page.getByText(/incorrect email or password/i)).toBeVisible()
  await logIn(page)
  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page.locator('input[type="email"]')).toBeVisible()
})

test('the app opens at once and stays signed in while the server is away, but not with a token it refuses', async ({ page }) => {
  await logIn(page)
  await page.route('**/api/**', (route) => route.abort())
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible() // it used to sign you out
  await page.unroute('**/api/**')
  await page.reload()
  await expect(page.locator('.app-card').first()).toBeVisible()
  await page.evaluate(() => localStorage.setItem('jt_token', 'not-a-token'))
  await page.reload()
  await expect(page.locator('input[type="email"]')).toBeVisible()
  expect(await page.evaluate(() => localStorage.length)).toBe(0) // nothing of yours is left behind
})

test('an application added on the board shows up as a card', async ({ page }) => {
  await logIn(page)
  await page.getByRole('button', { name: 'Add application' }).click()
  await page.getByLabel('Company *').fill('Globex')
  await page.getByLabel('Role *').fill('Data Scientist')
  await page.locator('form').getByRole('button', { name: /save|add/i }).last().click()
  await expect(page.locator('.column').getByText('Globex')).toBeVisible()
})

test('a job you delete from the pipeline is back in Discover, where you can dismiss it', async ({ page }) => {
  const job = page.locator('.posting', { hasText: 'Paged 42' })
  const find = async () => {
    await page.goto('/discover')
    await page.getByPlaceholder('Search title, company, location').fill('Paged 42')
  }
  await logIn(page)
  await find()
  await job.getByRole('button', { name: 'Add to pipeline' }).click()
  await expect(page.getByRole('heading', { name: 'Paged 42' })).toBeVisible() // its own page
  await page.getByRole('button', { name: 'Delete' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByText('Application deleted')).toBeVisible()
  await find()
  await job.getByRole('button', { name: 'Dismiss' }).click()
  await expect(job).toHaveCount(0)
})

test('a job you dismiss stays away when a list that was asked for before comes in late', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  const rows = page.locator('.posting')
  const job = rows.filter({ hasText: 'Paged 33' })
  await expect(job).toHaveCount(1)
  let dismissed = false
  await page.route('**/api/jobs?*q=Paged+33*', async (route) => {
    const response = await route.fetch() // the job is still on New
    await expect.poll(() => dismissed).toBe(true)
    await route.fulfill({ response })
  })
  const [asked, late] = [page.waitForRequest(/q=Paged\+33/), page.waitForResponse(/q=Paged\+33/)]
  await page.getByPlaceholder('Search title, company, location').fill('Paged 33')
  await asked
  const told = page.waitForResponse((r) => r.request().method() === 'PATCH')
  await job.getByRole('button', { name: 'Dismiss' }).click()
  await told
  dismissed = true
  await late
  await expect(rows).toHaveCount(0) // what the search found, less what you dismissed
})

test('an application with no reply for weeks is offered as ghosted', async ({ page }) => {
  await logIn(page)
  await expect(page.getByText(/no reply for \d+\+ days/)).toBeVisible()
  await page.getByRole('button', { name: 'Review' }).click()
  await page.getByRole('button', { name: 'Not yet' }).click()
  await expect(page.getByText(/no reply for \d+\+ days/)).toHaveCount(0)
})
