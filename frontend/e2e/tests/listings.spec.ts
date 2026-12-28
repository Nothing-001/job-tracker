// Jobs found on a page that only lists them, and the browser window that fills in a form: what each says, and where it leads.
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { api, logIn } from './helpers'

const LISTING = 'https://jobsforfreshers.example/acme-off-campus-drive/'
const OWN = 'https://careers.acme.example/job/ACME2016168'

/** The first job in Discover, as if Google had found it on a job blog; what opening it finds is `found`. */
async function listedJob(page: Page, found: object, more: object = {}) {
  await page.addInitScript(() => {
    window.open = (url) => {
      document.documentElement.dataset.opened = String(url)
      return null
    }
  })
  await logIn(page)
  let job = {}
  await page.route('**/api/jobs?**', async (route) => {
    const list = await (await route.fetch()).json()
    job = { ...list.items[0], company: 'Acme', url: LISTING, listed_on: 'jobsforfreshers.example', can_find_own: true, twin_url: null, said_gone: false, ...more }
    await route.fulfill({ json: { ...list, items: [job, ...list.items.slice(1)] } })
  })
  await page.route('**/api/jobs/*/original', (route) => route.fulfill({ json: { ...job, can_find_own: false, twin_url: OWN, ...found } }))
  await page.goto('/discover')
  return page.locator('.posting').first()
}

test("a job found on a page that only lists it opens the company's own, once you've looked at it", async ({ page }) => {
  const job = await listedJob(page, { description: 'What the company itself says.', description_full: true })
  const opened = () => page.evaluate(() => document.documentElement.dataset.opened)
  await expect(job).toContainText('listed on jobsforfreshers.example')
  await job.getByRole('button', { name: 'Open', exact: true }).click()
  expect(await opened()).toBe(LISTING)
  await job.getByRole('button', { name: 'Details' }).click()
  await expect(job.getByRole('link', { name: 'found on jobsforfreshers.example' })).toHaveAttribute('href', LISTING)
  await expect(job).toContainText('What the company itself says.')
  await job.getByRole('button', { name: 'Open', exact: true }).click()
  expect(await opened()).toBe(OWN)
})

test('a listing that a site made from a template says so', async ({ page }) => {
  await listedJob(page, {}, { same_text: 7, can_find_own: false })
  await expect(page.locator('.posting').first().getByText('Same text for 7 companies')).toHaveAttribute('title', /^jobsforfreshers\.example shows this same text/)
  await expect(page.locator('.posting').nth(1).getByText('Same text for')).toHaveCount(0)
})

test('a job that is gone from its own site says so, and can be closed right there', async ({ page }) => {
  const job = await listedJob(page, { said_gone: true })
  await job.getByRole('button', { name: 'Details' }).click()
  await expect(job.getByText('Probably gone')).toBeVisible()
  await expect(job).toContainText("Acme's own page says this job isn't there any more")
  await expect(job.getByRole('button', { name: 'Mark as closed' })).toBeVisible()
})

test('a job that two sites list is one row, until you say that they are two jobs', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  await page.getByPlaceholder('Search title, company, location').fill('Hiring: Platform Engineer') // what only the other site says
  const row = page.locator('.posting')
  await expect(row).toHaveCount(1)
  await expect(row.locator('.item-name')).toHaveText('Platform Engineer')
  await row.getByRole('button', { name: '1 more listing' }).click()
  await expect(row.getByText('jobboard.example')).toBeVisible()
  await expect(row.getByRole('link', { name: 'Hiring: Platform Engineer (Noida)' })).toHaveAttribute('href', 'https://jobboard.example/platform-engineer')
  await row.getByRole('button', { name: 'Not the same job' }).click()
  await expect(page.getByText('is a job of its own now, on New.')).toBeVisible()
  await expect(row.locator('.item-name')).toHaveText('Hiring: Platform Engineer (Noida)')
  await page.getByPlaceholder('Search title, company, location').fill('Twice Labs')
  await expect(row).toHaveCount(2)
  await expect(page.getByRole('button', { name: 'more listing' })).toHaveCount(0)
})

test('while the window fills in a form, the page says what it is doing and when it is your turn', async ({ page }) => {
  await logIn(page)
  const { id } = await api(page, 'POST', '/api/applications', { company: 'Acme', role: 'Software Engineer', job_url: LISTING })
  await page.route('**/api/autofill/status', (route) =>
    route.fulfill({ json: { enabled: true, playwright_installed: true, is_owner: true, browser: 'msedge' } }))
  let now: object = { state: 'none', note: '', filled: 0, needs_input: [], left_alone: [], posting_url: null, open_url: null, error: null }
  await page.route(`**/api/applications/${id}/autofill`, (route) =>
    route.fulfill({ json: route.request().method() === 'POST' ? { started: true, message: 'A browser window is opening.', warnings: [] } : now }))
  await page.goto(`/applications/${id}`)
  await page.getByRole('button', { name: 'Fill application' }).click()
  const card = page.locator('.autofill-card')
  await expect(card).toContainText('A browser window is opening.')
  await expect(card).toContainText('Finding the way to the form…')

  now = { ...now, state: 'waiting', note: 'Sign in or create your account on careers.acme.example yourself.', posting_url: OWN }
  await expect(card).toContainText('Your turn: Sign in or create your account')
  await expect(card).not.toContainText('Finding the way')

  now = { ...now, state: 'filled', note: '', filled: 7, needs_input: ['Expected CTC *'] }
  await expect(card).toContainText('Filled 7 fields so far')
  await expect(card).toContainText('Expected CTC *')
  await expect(card).not.toContainText('Your turn')

  await card.getByRole('button', { name: "Use it as this application's link" }).click()
  await expect(page.locator('.fact', { hasText: 'Job post' }).getByRole('link')).toHaveAttribute('href', OWN)
  await expect(card.getByRole('button', { name: "Use it as this application's link" })).toHaveCount(0)

  now = { ...now, state: 'ended' }
  await expect(card).toContainText('Filled 7 fields. Review everything')
  await expect(card.getByRole('button', { name: 'I submitted it: mark as Applied' })).toBeVisible()
})
