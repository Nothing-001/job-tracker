// What holds for every page: it fits a phone, keeps its Content-Security-Policy, and does what you press once.
import { expect, test } from '@playwright/test'
import { PAGES, logIn } from './helpers'

test('on a new computer the first page makes an account, and a sign-in is one press away', async ({ page }) => {
  await page.route('**/api/auth/options', (route) => route.fulfill({ json: { registration_open: true, first: true } }))
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible()
  await page.getByRole('button', { name: 'Have an account? Log in' }).click()
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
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

test('on a phone the menu names four pages, and More has the others and Log out', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  await logIn(page)
  const menu = page.getByRole('navigation', { name: 'Main' })
  await expect(menu.getByRole('link')).toHaveText([/^Pipeline/, /^Discover/, /^Inbox/, /^Upcoming/])
  await expect(page.getByRole('button', { name: 'Log out' })).toBeHidden()
  const more = menu.getByRole('button', { name: 'More' })
  await more.click()
  await expect(page.getByRole('button', { name: 'Log out' })).toBeVisible()
  await page.mouse.click(180, 60) // beside it
  await expect(menu.getByRole('link')).toHaveCount(4)
  await more.click()
  await menu.getByRole('link', { name: 'Resumes' }).click()
  await expect(page.getByRole('heading', { name: 'Resumes' })).toBeVisible()
  await expect(menu.getByRole('link')).toHaveCount(4)

  // Its name has room beside the buttons, and the board shows the stages that have something in them.
  expect((await page.locator('.resume-head > .grow').first().boundingBox())!.width).toBeGreaterThan(200)
  await menu.getByRole('link', { name: 'Pipeline' }).click()
  await expect(page.locator('.app-card').first()).toBeInViewport()
  await expect(page.locator('.column', { hasText: 'Interviewing' })).toBeHidden()
})

test('the inbox opens with your updates, twenty at a time, and keeps job alerts apart', async ({ page }) => {
  await logIn(page)
  const email = (id: number, category: string) => ({ id, account_email: 'me@example.com', from_email: 'hr@acme.io', from_name: 'Acme', subject: `Email ${id}`,
    snippet: 'Hello', received_at: '2026-12-20T10:00:00', category, company: null, role: null, application_id: null, application_label: null,
    action: null, details: {}, processed_by: 'rules', ignored: false })
  await page.route('**/api/emails**', (route) => {
    const kind = new URL(route.request().url()).searchParams.get('category')
    return route.fulfill({ json: kind ? [email(99, kind)] : Array.from({ length: 25 }, (_, i) => email(i, 'rejection')) })
  })
  await page.route('**/api/gmail/status', async (route) => {
    const body = await (await route.fetch()).json()
    await route.fulfill({ json: { ...body, accounts: [{ id: 1, email: 'me@example.com', status: 'ok', last_error: null, is_default_sender: true, last_synced_at: null }] } })
  })
  await page.goto('/inbox')
  const list = page.locator('.email')
  await expect(list).toHaveCount(20)
  await page.getByRole('button', { name: 'Show 5 more' }).click()
  await expect(list).toHaveCount(25)
  await page.getByRole('button', { name: 'Job alerts' }).click()
  await expect(list).toHaveText([/Email 99/])
  await expect(list.getByRole('button', { name: 'Reply' })).toHaveCount(0) // nobody to reply to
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
  const row = page.locator('.posting').first()
  await row.getByRole('button', { name: 'Details' }).click()
  await row.getByRole('button', { name: 'Still open?' }).click()
  await expect(row).toContainText('Try again in 20 s') // not "its site didn't answer"
})
