// The main paths through the website, in a real browser: signing in, the board, Discover and rating, phone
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
