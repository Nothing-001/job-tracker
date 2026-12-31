// What jobs pay: what you know yourself, and the lowest pay you want to see.
import { expect, test } from '@playwright/test'
import type { Page } from '@playwright/test'
import { api, logIn } from './helpers'

const rows = (page: Page) => page.locator('.posting')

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

test('the slider starts at the pay in your settings, and so does what the menu counts', async ({ page }) => {
  await logIn(page)
  const { items } = await api(page, 'GET', '/api/jobs?q=Paged 103')
  const id = items.find((p: { company: string }) => p.company === 'Paged 103').id
  await api(page, 'PUT', `/api/jobs/${id}/pay`, { text: '8 LPA' })
  await page.goto('/settings?tab=search')
  const [accept, starts] = [page.getByLabel("Lowest pay you'd accept (lakhs a year)"), page.getByLabel('Min pay slider starts at (lakhs a year)')]
  await expect(starts).toHaveValue('0')
  const [left, right] = [await accept.boundingBox(), await starts.boundingBox()]
  expect([right!.y, right!.x > left!.x + left!.width]).toEqual([left!.y, true]) // side by side
  await starts.fill('9')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.locator('.save-bar')).toHaveCount(0)

  await page.getByRole('link', { name: 'Discover' }).first().click()
  const slider = page.getByRole('slider', { name: 'Min pay' })
  await expect(slider).toHaveAttribute('aria-valuetext', '₹9 LPA')
  await expect(page.getByText('1 more job pays less than ₹9 LPA. Lower the minimum pay to see it.')).toBeVisible()
  const opens = await api(page, 'GET', '/api/jobs?min_score=yours&min_pay=yours&limit=1')
  expect(await api(page, 'GET', '/api/overview/sidebar')).toMatchObject({ jobs: opens.total })
  await page.getByPlaceholder('Search title, company, location').fill('Paged 103')
  await expect(page.getByText('Nothing that pays this much')).toBeVisible()
  await slider.fill('0') // moved to Any, it stays there, whatever your settings say
  await expect(slider).toHaveAttribute('aria-valuetext', 'Any')
  await expect(rows(page)).toHaveCount(1)

  await api(page, 'PUT', `/api/jobs/${id}/pay`, { text: '' })
  await api(page, 'PUT', '/api/settings/preferences', { min_pay: 0 })
})

for (const [size, viewport] of Object.entries({ 'a laptop': { width: 1280, height: 720 }, 'a phone': { width: 390, height: 844 } })) {
  test(`on ${size}, the lowest pay leaves out jobs that pay less, says how many, and is there when you come back`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await logIn(page)
    const { items } = await api(page, 'GET', '/api/jobs?q=Paged 10') // 11 jobs, and nobody knows what they pay
    const pays = (company: string, text: string) =>
      api(page, 'PUT', `/api/jobs/${items.find((p: { company: string }) => p.company === company).id}/pay`, { text })
    await pays('Paged 101', '8 LPA')
    await pays('Paged 102', '7-14 LPA')
    await page.goto('/discover')
    await page.getByPlaceholder('Search title, company, location').fill('Paged 10')
    const filters = page.getByRole('button', { name: 'Filters' })
    if (viewport.width < 640) await filters.click()
    const [jobs, slider] = [rows(page), page.getByRole('slider', { name: 'Min pay' })]
    await expect(jobs).toHaveCount(items.length)
    await expect(slider).toHaveAttribute('aria-valuetext', 'Any')
    await slider.fill('10')
    await expect(page.getByText('1 more job pays less than ₹10 LPA. Lower the minimum pay to see it.')).toBeVisible()
    await expect(jobs).toHaveCount(items.length - 1) // the one that may pay 14 stays, and so do those whose pay isn't known
    await expect(jobs.filter({ hasText: 'Paged 101' })).toHaveCount(0)
    if (viewport.width < 640) await expect(filters).toHaveText('Filters (1)')

    await page.getByRole('link', { name: 'Upcoming' }).first().click()
    await page.goBack()
    await expect(jobs).toHaveCount(items.length - 1)
    await page.getByPlaceholder('Search title, company, location').fill('Paged 101')
    await expect(page.getByText('Nothing that pays this much')).toBeVisible()
    await page.getByRole('tab', { name: 'Saved', exact: true }).click()
    await expect(slider).toHaveCount(0) // it's for New, like the score
    await pays('Paged 101', '')
    await pays('Paged 102', '')
  })
}
