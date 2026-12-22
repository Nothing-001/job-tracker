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
