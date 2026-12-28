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

const rows = (page: Page) => page.locator('.posting')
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

/** Has the server say that a check is under way, until `running` is false. It counts how often the website asks how it goes. */
async function aCheck(page: Page) {
  const check = { running: true, asked: 0 }
  await page.route('**/api/overview/discover', async (route) => {
    await route.fulfill({ json: { ...(await (await route.fetch()).json()), checking: check.running } })
  })
  await page.route('**/api/jobs/refresh', async (route) => {
    check.asked += 1
    await new Promise((r) => setTimeout(r, 300)) // long enough to change tab while an answer is on its way
    const result = check.running ? null : { sources: 0, failed: 0, fetched: 10, added: 2, ai_scored: 0 }
    await route.fulfill({ json: { state: check.running ? 'running' : 'done', phase: 'Reading', done: 1, total: 9, result } })
  })
  return check
}

test('a check is followed by one loop and reported once, whatever you open meanwhile', async ({ page }) => {
  await logIn(page)
  const check = await aCheck(page)
  await page.goto('/discover')
  await expect(page.getByRole('button', { name: 'Checking…' })).toBeVisible()
  for (const tab of ['Saved', 'New', 'Closed', 'New']) {
    await page.getByRole('tab', { name: tab, exact: true }).click()
    await page.waitForTimeout(150)
  }
  check.asked = 0
  await page.waitForTimeout(3600)
  expect(check.asked).toBeLessThanOrEqual(3) // one loop asks every 1.8 s here; four loops would have asked eight times
  check.running = false
  await expect(page.getByText(/^Checked 0 sources/)).toHaveCount(1)
  await page.waitForTimeout(2000)
  await expect(page.getByText(/^Checked 0 sources/)).toHaveCount(1)
})

test('a check that ended while you were on another page is no news when you come back', async ({ page }) => {
  await logIn(page)
  const check = await aCheck(page)
  const open = (to: string) => page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: to }).click()
  await open('Discover')
  await expect(page.getByRole('button', { name: 'Checking…' })).toBeVisible()
  await open('Pipeline')
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
  Object.assign(check, { running: false, asked: 0 })
  await open('Discover') // it shows its last answer first, which has the check running
  await expect.poll(() => check.asked).toBe(1)
  await page.waitForTimeout(800)
  expect(await page.getByText(/^Checked /).count()).toBe(0) // now, and not once a message has gone again
  await expect(page.getByRole('button', { name: 'Check now' })).toBeEnabled()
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
  await page.getByText('Job-alert emails').click()
  await expect(page.getByText('5 jobs from 3 emails, last email 10 min ago')).toBeVisible()
})

test('Sources says once what went wrong, and fetches a part when you open it', async ({ page }) => {
  await logIn(page)
  await page.route('**/api/jobs/sources', async (route) => {
    const body = await (await route.fetch()).json()
    const site = (name: string, error: string | null) => ({ token: `lever:${name}`, label: name, platform: 'Lever', board: name,
      careers_url: 'https://jobs.lever.co/acme', ok: !error, fetched: 0, kept: 0, error, skipped: null, resolved: null, note: null, dropped: {} })
    const busy = 'connected but didn\'t answer in time.'
    body.custom = [site('Acme', `Acme: ${busy}`), site('Bolt', `Bolt: ${busy}`), site('Core', null),
      site('Dyno', 'dyno.wd1.myworkdayjobs.com answered with a bot check instead of its jobs.')]
    await route.fulfill({ json: body })
  })
  const asked: string[] = []
  page.on('request', (r) => asked.push(new URL(r.url()).pathname))
  await page.goto('/discover?view=sources')
  const card = page.locator('.not-read')
  await expect(card.getByRole('heading')).toHaveText('Not read last time (3)')
  await expect(card.getByText('Connected but didn\'t answer in time.')).toHaveCount(1) // for Acme and Bolt together
  await expect(card.getByText('Answered with a bot check instead of its jobs.')).toHaveCount(1)
  await expect(card.getByRole('link')).toHaveText(['Acme', 'Bolt', 'Dyno'])
  expect(asked).not.toContain('/api/jobs/sources/registry')
  await page.getByText('Every source').click()
  await expect(page.getByText(/places jobs could come from/)).toBeVisible()
})

for (const [size, viewport] of [['a laptop', { width: 1280, height: 720 }], ['a phone', { width: 360, height: 740 }]] as const) {
  test(`on ${size}, a job says why it fits in full, and its buttons stay put as it opens`, async ({ page }) => {
    const why = 'An early-career role in Noida that matches your Python and PyTorch projects, though it asks for some Kubernetes, which your resume does not show.'
    await page.setViewportSize(viewport)
    await page.route('**/api/jobs?**', async (route) => {
      const list = await (await route.fetch()).json()
      Object.assign(list.items[0], { ai_summary: why, ai_reasons: ['Python'], ai_gaps: ['Kubernetes'] })
      await route.fulfill({ json: list })
    })
    await logIn(page)
    await page.goto('/discover')
    const job = rows(page).first()
    await expect(job.getByText(why)).toBeVisible()
    expect(await job.locator('.why').evaluate((e) => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight)).toBe(true)
    const add = job.getByRole('button', { name: 'Add to pipeline' })
    const before = await add.boundingBox()
    await job.getByRole('button', { name: 'Details' }).click()
    await expect(job.getByText('Kubernetes', { exact: true })).toBeVisible()
    expect(await add.boundingBox()).toEqual(before)
  })
}

test('a job you mark as closed is on the Closed tab, where you can open it again', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  await page.getByPlaceholder('Search title, company, location').fill('Paged 77')
  const job = page.locator('.posting', { hasText: 'Paged 77' })
  await job.getByRole('button', { name: 'Details' }).click()
  await job.getByRole('button', { name: 'Mark as closed' }).click()
  await expect(job).toHaveCount(0)
  await page.getByRole('tab', { name: 'Closed', exact: true }).click()
  await job.getByRole('button', { name: 'Details' }).click()
  await job.getByRole('button', { name: 'Mark as open' }).click()
  await expect(job).toHaveCount(0)
})

test('a job says until when you can apply, and the day goes with it to the pipeline', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  const job = rows(page).filter({ hasText: 'Paged 5 ·' })
  await expect(job.getByText(/^apply by \d+ \w+/)).toBeVisible()
  await job.getByRole('button', { name: 'Add to pipeline' }).click()
  await expect(job).toHaveCount(0)
  await page.goto('/upcoming')
  await expect(page.locator('.upcoming li', { hasText: 'Paged 5 —' })).toContainText('Deadline')
})

test('pay you know is entered on the job itself, and taken back there', async ({ page }) => {
  await logIn(page)
  await page.goto('/discover')
  const row = rows(page).filter({ hasText: 'Machine Learning Engineer 10' })
  await row.getByRole('button', { name: 'Details' }).click()
  await row.getByRole('button', { name: 'I know the pay' }).click()
  const box = row.getByLabel('What this job pays')
  await box.fill('quite a lot')
  await box.press('Enter')
  await expect(row.getByText('Write the pay like 18-22 LPA, or 40,000 a month.')).toBeVisible()
  await box.fill('18-22')
  await box.press('Enter')
  await expect(row.locator('.pay-inline')).toHaveText('₹18–22 LPA') // numbers alone are lakhs a year; no ≈, it's no estimate
  await expect(row.getByText("You entered this pay. Company 10's other jobs are estimated from it.")).toBeVisible()
  await row.getByRole('button', { name: 'Remove it' }).click()
  await expect(row.getByText('Pay not stated.')).toBeVisible()
  await expect(row.locator('.pay-inline')).toHaveCount(0)
})

for (const [size, viewport] of Object.entries({ 'a laptop': { width: 1280, height: 720 }, 'a phone': { width: 390, height: 844 } })) {
  test(`on ${size}, the lowest pay leaves out jobs that pay less, says how many, and is there when you come back`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await logIn(page)
    const { items } = await api(page, 'GET', '/api/jobs?q=Machine Learning Engineer')
    const known: [{ id: number }, string][] = [[items[0], '8 LPA'], [items[1], '7-14 LPA']] // nobody knows what the others pay
    for (const [job, text] of known) await api(page, 'PUT', `/api/jobs/${job.id}/pay`, { text })
    await page.goto('/discover')
    await page.getByPlaceholder('Search title, company, location').fill('Machine Learning Engineer')
    const filters = page.getByRole('button', { name: 'Filters' })
    if (viewport.width < 640) await filters.click()
    const [jobs, slider] = [rows(page), page.getByRole('slider', { name: 'Min pay' })]
    await expect(jobs).toHaveCount(items.length)
    await expect(slider).toHaveAttribute('aria-valuetext', 'Any')
    await slider.fill('10')
    await expect(page.getByText('1 more job pays less than ₹10 LPA. Lower the minimum pay to see it.')).toBeVisible()
    await expect(jobs).toHaveCount(items.length - 1) // the one that may pay 14 stays, and so do those whose pay isn't known
    await expect(jobs.filter({ hasText: items[0].company })).toHaveCount(0)
    if (viewport.width < 640) await expect(filters).toHaveText('Filters (1)')

    await page.getByRole('link', { name: 'Upcoming' }).first().click()
    await page.goBack()
    await expect(jobs).toHaveCount(items.length - 1)
    await page.getByPlaceholder('Search title, company, location').fill(items[0].title)
    await expect(page.getByText('Nothing that pays this much')).toBeVisible()
    await page.getByRole('tab', { name: 'Saved', exact: true }).click()
    await expect(slider).toHaveCount(0) // it's for New, like the score
    for (const [job] of known) await api(page, 'PUT', `/api/jobs/${job.id}/pay`, { text: '' })
  })
}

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
