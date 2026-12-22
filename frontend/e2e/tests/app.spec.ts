// The main paths through the website, in a real browser: signing in, the board, Discover and rating, settings, phone
// widths, and no page breaking its Content-Security-Policy.
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'

const EMAIL = 'e2e@example.com'
const PASSWORD = 'E2e-test-password-1'
const PAGES = ['/', '/discover', '/inbox', '/outreach', '/upcoming', '/analytics', '/resumes', '/settings?tab=connections']

async function logIn(page: Page) {
  await page.goto('/')
  await page.locator('input[type="email"]').fill(EMAIL)
  await page.locator('input[type="password"]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
}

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

test('an application added on the board shows up as a card', async ({ page }) => {
  await logIn(page)
  await page.getByRole('button', { name: 'Add application' }).click()
  await page.getByLabel('Company *').fill('Globex')
  await page.getByLabel('Role *').fill('Data Scientist')
  await page.locator('form').getByRole('button', { name: /save|add/i }).last().click()
  await expect(page.locator('.column').getByText('Globex')).toBeVisible()
})

test('an application with no reply for weeks is offered as ghosted', async ({ page }) => {
  await logIn(page)
  await expect(page.getByText(/no reply for \d+\+ days/)).toBeVisible()
  await page.getByRole('button', { name: 'Review' }).click()
  await page.getByRole('button', { name: 'Not yet' }).click()
  await expect(page.getByText(/no reply for \d+\+ days/)).toHaveCount(0)
})

test('Discover lists postings and opens a full description', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  await expect(page.getByText('Machine Learning Engineer 0')).toBeVisible()
  await page.getByRole('button', { name: 'Details' }).first().click()
  await page.getByRole('button', { name: 'Show full description' }).first().click()
  await expect(page.getByRole('button', { name: 'Show less' }).first()).toBeVisible()
})

const rows = (page: Page) => page.locator('.item.compact')
const showMore = (page: Page) => page.getByRole('button', { name: /^Show \d+ more/ })
/** How many jobs the tab has, from the "All sources (112)" choice. */
const onTab = async (page: Page) => Number((await page.getByLabel('Where from').locator('option').first().innerText()).match(/\d+/)![0])

test('Discover reaches every job, page by page', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  await expect(rows(page)).toHaveCount(50)
  const all = await onTab(page)
  expect(all).toBeGreaterThan(100)

  // Dismiss one from the first page: the count follows, and no job is skipped on the next pages.
  await page.getByRole('button', { name: 'Dismiss' }).first().click()
  await expect(rows(page)).toHaveCount(49)
  expect(await onTab(page)).toBe(all - 1)
  while (await showMore(page).isVisible()) {
    const before = await rows(page).count()
    await showMore(page).click()
    await expect.poll(() => rows(page).count()).toBeGreaterThan(before)
  }
  await expect(rows(page)).toHaveCount(all - 1)

  // Sorting covers the jobs on every page: the newest is the worst match, at the very end of the usual order.
  await expect(rows(page).last()).toContainText('Paged 109')
  await page.getByLabel('Sort').selectOption('newest')
  await expect(rows(page).first()).toContainText('Paged 109')
})

test('a slow answer for the tab you left never shows under the one you are on', async ({ page }) => {
  await logIn(page)
  await page.route('**/api/jobs?*', async (route) => {
    if (route.request().url().includes('status=new')) await new Promise((r) => setTimeout(r, 1200))
    await route.continue()
  })
  const late = page.waitForResponse((r) => r.url().includes('/api/jobs?') && r.url().includes('status=new'))
  await page.goto('/discover')
  await page.waitForRequest((r) => r.url().includes('status=new'))
  await page.getByRole('tab', { name: 'Closed', exact: true }).click()
  await expect(page.getByText('Nothing here')).toBeVisible()
  await (await late).finished()
  await page.waitForTimeout(300)
  await expect(rows(page)).toHaveCount(0)
})

test('a check is followed by one loop and reported once, whatever you open meanwhile', async ({ page }) => {
  await logIn(page)
  let asked = 0
  let running = true
  await page.route('**/api/jobs/refresh', async (route) => {
    asked += 1
    await new Promise((r) => setTimeout(r, 300)) // long enough to change tab while an answer is on its way
    const result = running ? null : { sources: [], fetched: 10, added: 2, ai_scored: 0, errors: [], seconds: 1 }
    await route.fulfill({ json: { state: running ? 'running' : 'done', phase: 'Reading', done: 1, total: 9, result } })
  })
  await page.goto('/discover')
  await expect(page.getByRole('button', { name: 'Checking…' })).toBeVisible()
  for (const tab of ['Saved', 'New', 'Closed', 'New']) {
    await page.getByRole('tab', { name: tab, exact: true }).click()
    await page.waitForTimeout(150)
  }
  asked = 0
  await page.waitForTimeout(3600)
  expect(asked).toBeLessThanOrEqual(3) // one loop asks every 1.8 s here; four loops would have asked eight times
  running = false
  await expect(page.getByText(/^Checked 0 sources/)).toHaveCount(1)
  await page.waitForTimeout(2000)
  await expect(page.getByText(/^Checked 0 sources/)).toHaveCount(1)
})

test('an alert about the sources opens their tab, with times in your own zone', async ({ browser }) => {
  const page = await (await browser.newContext({ timezoneId: 'Asia/Kolkata' })).newPage()
  await logIn(page)
  await page.route('**/api/jobs/sources', async (route) => {
    const res = await route.fetch()
    const body = await res.json()
    const tenMinutesAgo = new Date(Date.now() - 10 * 60_000).toISOString().slice(0, 19) // as the server sends it: UTC, unsaid
    Object.assign(body.alerts[0], { emails: 3, jobs: 5, last_email: tenMinutesAgo })
    await route.fulfill({ json: body })
  })
  await page.goto('/discover?view=sources')
  await expect(page.getByText('5 jobs from 3 emails, last email 10 min ago')).toBeVisible()
})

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

test('rating a job on the Rate tab counts it', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  await page.getByRole('tab', { name: 'Rate', exact: true }).click()
  await expect(page.getByText('0 rated')).toBeVisible()
  await page.getByRole('button', { name: /^Good/ }).click()
  await expect(page.getByText(/^1 rated/)).toBeVisible()
  await page.keyboard.press('3')
  await expect(page.getByText(/^2 rated/)).toBeVisible()
})

test('every page fits a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  await logIn(page)
  for (const path of PAGES) {
    await page.goto(path)
    await page.waitForLoadState('networkidle')
    const wider = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    expect(wider, `${path} is wider than the screen`).toBeLessThanOrEqual(1)
  }
})

test('no page breaks its Content-Security-Policy', async ({ page }) => {
  const refused: string[] = []
  page.on('console', (m) => {
    if (/Content Security Policy|Refused to/i.test(m.text())) refused.push(`${page.url()}: ${m.text()}`)
  })
  await logIn(page)
  for (const path of [...PAGES, '/offline.html']) {
    await page.goto(path)
    await page.waitForLoadState('networkidle')
  }
  expect(refused).toEqual([])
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
