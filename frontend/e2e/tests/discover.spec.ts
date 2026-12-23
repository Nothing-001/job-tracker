// Discover: its lists, a check, its Sources and Rate tabs.
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { api, logIn } from './helpers'

test('Discover lists postings and opens a full description', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  await expect(page.getByText('Machine Learning Engineer 0')).toBeVisible()
  await page.getByRole('button', { name: 'Details' }).first().click()
  await page.getByRole('button', { name: 'Show full description' }).first().click()
  await expect(page.getByRole('button', { name: 'Show less' }).first()).toBeVisible()
})

test('a job stored without its description gets it as you open it, or says why not', async ({ page }) => {
  const without: { id: number }[] = []
  await page.route('**/api/jobs?**', async (route) => {
    const list = await (await route.fetch()).json()
    for (const job of list.items.slice(0, 2)) without.push(Object.assign(job, { description: null }))
    await route.fulfill({ json: list })
  })
  await page.route('**/api/jobs/*/description', (route) => {
    const first = route.request().url().includes(`/${without[0].id}/`)
    const answer = first ? { json: { ...without[0], description: 'Read just now' } } : { status: 502, json: { detail: 'Its site no longer has this job.' } }
    return route.fulfill(answer)
  })
  await logIn(page)
  await page.goto('/discover')
  await rows(page).nth(0).getByRole('button', { name: 'Details' }).click()
  await expect(rows(page).nth(0)).toContainText('Read just now')
  await rows(page).nth(1).getByRole('button', { name: 'Details' }).click()
  await expect(rows(page).nth(1)).toContainText('Its site no longer has this job.')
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

test('jobs asking for too much experience and internships are hidden by their switches in Settings', async ({ page }) => {
  const find = async (company: string) => {
    await page.goto('/discover')
    await page.getByPlaceholder('Search title, company, location').fill(company)
  }
  const change = async (name: string, on: boolean) => {
    await page.getByRole('link', { name: 'Change this in Settings' }).click()
    await page.getByRole('switch', { name }).setChecked(on)
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByText(/^Saved\. Press Check now/)).toBeVisible()
  }
  await logIn(page)
  await find('Summer')
  await expect(rows(page)).toHaveCount(1) // internships stay until you hide them
  await find('Veteran')
  await expect(page.getByText('Nothing new right now')).toBeVisible()
  await expect(page.getByText('Not shown: 2 jobs asking for 3 or more years of experience.')).toBeVisible()

  await change('Hide internships', true)
  await find('Summer')
  await expect(page.getByText('Nothing new right now')).toBeVisible()
  await expect(page.getByText('Not shown: 1 internship.')).toBeVisible() // the count follows the search
  await find('')
  await expect(page.getByText('Not shown: 2 jobs asking for 3 or more years of experience and 1 internship.')).toBeVisible()

  await change('Hide jobs that ask for 3 or more years of experience', false)
  await find('Veteran')
  await page.getByRole('button', { name: 'Show them' }).click()
  await expect(rows(page)).toHaveCount(2)
  await expect(rows(page).first()).toContainText('asks 5+ yrs')
  await expect(page.getByText('Not shown:')).toHaveCount(0)
  await api(page, 'PUT', '/api/settings/preferences', { hide_over_level: true, hide_internships: false }) // as the other tests expect it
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
  await page.route('**/api/overview/discover', async (route) => {
    await route.fulfill({ json: { ...(await (await route.fetch()).json()), checking: running } })
  })
  await page.route('**/api/jobs/refresh', async (route) => {
    asked += 1
    await new Promise((r) => setTimeout(r, 300)) // long enough to change tab while an answer is on its way
    const result = running ? null : { sources: 0, failed: 0, fetched: 10, added: 2, ai_scored: 0 }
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
