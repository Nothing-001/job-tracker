// What holds for every page: it fits a phone, keeps its Content-Security-Policy, and does what you press once.
import { expect, test } from '@playwright/test'
import { PAGES, logIn } from './helpers'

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

test('pressing Save twice saves once', async ({ page }) => {
  await logIn(page)
  const sent: string[] = []
  await page.route('**/api/resumes', async (route) => {
    if (route.request().method() !== 'POST') return route.fallback()
    sent.push(route.request().postDataJSON().name)
    const answer = await route.fetch()
    await new Promise((done) => setTimeout(done, 400)) // long enough for a second press
    await route.fulfill({ response: answer })
  })
  await page.goto('/resumes')
  await page.getByRole('button', { name: 'Add version' }).first().click()
  await page.getByLabel('Name *').fill('Pressed twice')
  await page.getByRole('button', { name: 'Save', exact: true }).dblclick()
  await expect(page.getByText('Saved')).toBeVisible()
  await page.waitForTimeout(600)
  expect(sent).toEqual(['Pressed twice'])
  await expect(page.locator('.resume', { hasText: 'Pressed twice' })).toHaveCount(1)
})

test('what went wrong is said where you pressed', async ({ page }) => {
  await logIn(page)
  const busy = { status: 429, json: { detail: 'Too many requests. Try again in 20 s.' } }
  await page.route('**/api/notifications/settings', (route) => route.fulfill(busy))
  await page.goto('/settings?tab=phone')
  await page.getByRole('switch', { name: 'New strong matches' }).click()
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.locator('.toast.error')).toContainText('Try again in 20 s')
  await expect(page.locator('.save-bar')).toContainText('Try again in 20 s') // still there, so it can be pressed again

  await page.route('**/api/jobs/*/still-open', (route) => route.fulfill(busy))
  await page.goto('/discover')
  const row = page.locator('.item.compact').first()
  await row.getByRole('button', { name: 'Details' }).click()
  await row.getByRole('button', { name: 'Still open?' }).click()
  await expect(row).toContainText('Try again in 20 s') // not "its site didn't answer"
})
