// How the pages move, and how you find one when you come back to it (frontend/src/motion.ts and kept.ts).
import { expect, test } from '@playwright/test'
import type { Locator, Page } from '@playwright/test'
import { EMAIL, PASSWORD, late, logIn } from './helpers'

const go = (page: Page, to: string) => page.getByRole('navigation', { name: 'Main' }).getByRole('link', { name: to }).click()
/** A job on the page that's open, not on one that's still fading out. */
const job = (page: Page, company: string) => page.locator('main > :not([inert]) .posting:not([inert])', { hasText: company })

/** Notes what fades out, by its class, and where it is then; and how many rows glide. */
const watch = (page: Page) =>
  page.evaluate(() => {
    const seen = { left: [] as string[], at: [] as number[][], glided: 0 }
    Object.assign(window, { seen })
    new MutationObserver((changes) => {
      for (const node of changes.flatMap((c) => [...c.addedNodes])) {
        if (!(node instanceof HTMLElement && 'leaving' in node.dataset)) continue
        const { x, y, width } = node.getBoundingClientRect()
        seen.left.push(node.className || 'page')
        seen.at.push([x, y, width].map(Math.round))
      }
    }).observe(document.body, { subtree: true, childList: true })
    const animate = Element.prototype.animate
    Element.prototype.animate = function (frames, how) {
      if (frames && 'transform' in frames) seen.glided++
      return animate.call(this, frames, how)
    }
  })
const seen = (page: Page) => page.evaluate(() => (window as unknown as { seen: { left: string[]; at: number[][]; glided: number } }).seen)
const placeOf = async (what: Locator) => {
  const { x, y, width } = (await what.boundingBox())!
  return [x, y, width].map(Math.round)
}

test('what you leave fades out, and nothing of it stays behind', async ({ page }) => {
  await logIn(page, { fading: true })
  await watch(page)
  await go(page, 'Discover')
  await expect(job(page, 'Paged 2')).toHaveCount(1 + 10) // 2, and 20 to 29
  await page.getByRole('button', { name: 'Import a job' }).click()
  await expect(page.locator('.modal-backdrop')).toHaveCSS('opacity', '1') // it has come in
  await page.keyboard.press('Escape')
  await go(page, 'Settings')
  await expect(page.getByRole('heading', { name: 'What to look for' })).toBeVisible()
  await expect(page.locator('[data-leaving]')).toHaveCount(0)
  expect((await seen(page)).left).toEqual(['page', 'modal-backdrop', 'page'])
})

for (const width of [1280, 1920])
  test(`what fades out does it where it was, on a screen ${width} wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 }) // a big screen shows everything larger
    await logIn(page, { fading: true })
    await page.goto('/discover')
    await job(page, 'Paged 9').first().waitFor()
    await expect(page.locator('.list')).toHaveCSS('opacity', '1') // it has come in: what can't be seen yet doesn't fade out
    await page.evaluate(() => window.scrollTo(0, 60))
    await watch(page)
    const list = await placeOf(page.locator('.list'))
    await page.getByRole('tab', { name: 'Sources' }).click() // the search above the list goes too
    await page.locator('.fold').first().waitFor()
    await go(page, 'Settings')
    await page.getByRole('switch', { name: 'Hide internships' }).click()
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    const said = page.locator('.toast:not([inert])')
    await expect(said).toBeVisible()
    await expect(page.locator('[data-leaving]')).toHaveCount(0)
    const message = await placeOf(said)
    await said.getByRole('button', { name: 'Dismiss' }).click()
    await expect(page.locator('.toast')).toHaveCount(0)
    const { left, at } = await seen(page)
    for (const [what, was] of [['list', list], ['toast success', message]] as const)
      at[left.indexOf(what)].forEach((n, i) => expect(Math.abs(n - was[i]), `${what}: ${at[left.indexOf(what)]}, and it was at ${was}`).toBeLessThanOrEqual(1))
  })

for (const [motion, moves] of [['no-preference', true], ['reduce', false]] as const)
  test(`a job you dismiss fades out${moves ? ', and the ones below close the gap' : '; nothing travels where the device asks for less movement'}`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: motion })
    await logIn(page, { fading: true })
    await page.goto('/discover')
    await job(page, 'Paged 8').first().waitFor()
    await watch(page)
    const gone = job(page, `Paged ${moves ? 6 : 7} `)
    await gone.getByRole('button', { name: 'Dismiss' }).click()
    await expect(gone).toHaveCount(0)
    await expect(page.locator('[data-leaving]')).toHaveCount(0)
    const { left, glided } = await seen(page)
    expect(left).toEqual(['card posting'])
    expect(glided > 0).toBe(moves)
  })

test('Back finds a page as you left it, before the server has answered', async ({ page }) => {
  await page.setViewportSize({ width: 1000, height: 600 })
  await logIn(page, { fading: true })
  await go(page, 'Settings') // a long page, which is there at once the next time
  await expect(page.getByRole('heading', { name: 'What to look for' })).toBeVisible()
  await go(page, 'Discover')
  await page.getByPlaceholder('Search title, company, location').fill('Paged')
  await expect(job(page, 'Machine Learning')).toHaveCount(0)
  await page.getByRole('button', { name: /^Show \d+ more/ }).click()
  const far = job(page, 'Paged 71 ')
  await far.scrollIntoViewIfNeeded()
  await expect(far).toBeInViewport()
  await go(page, 'Settings')
  await expect(page.getByRole('heading', { name: 'The jobs you want' })).toBeVisible()
  expect(await page.evaluate(() => window.scrollY)).toBe(0) // a page you open starts at its top
  await late(page, '**/api/jobs?**')
  let answered = false
  const answer = page.waitForResponse('**/api/jobs?**').then(() => (answered = true))
  await page.goBack()
  await expect(far).toBeInViewport()
  await expect(page.getByPlaceholder('Search title, company, location')).toHaveValue('Paged')
  expect(answered).toBe(false)
  await answer
  await expect(far).toBeInViewport()
  await go(page, 'Settings')
  await go(page, 'Discover') // opened from the menu, it starts afresh
  await expect(page.getByPlaceholder('Search title, company, location')).toHaveValue('')
})

test('a phone that shows the way back itself, as you swipe, gets no second animation', async ({ page }) => {
  await logIn(page, { fading: true })
  await go(page, 'Upcoming')
  await expect(page.getByRole('heading', { name: 'Upcoming' })).toBeVisible() // on a slow machine it opened after the counting had begun
  await page.evaluate(() => Object.defineProperty(PopStateEvent.prototype, 'hasUAVisualTransition', { get: () => true }))
  await watch(page)
  await page.goBack()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
  await go(page, 'Upcoming')
  await expect(page.getByRole('heading', { name: 'Upcoming' })).toBeVisible()
  await expect(page.locator('[data-leaving]')).toHaveCount(0)
  expect((await seen(page)).left).toEqual(['page']) // only the one the menu took you from
})

test('the way back on a page is a step back, not one more page to go back through', async ({ page }) => {
  await logIn(page, { fading: true })
  await go(page, 'Upcoming')
  await go(page, 'Pipeline')
  await page.locator('.app-card').first().click()
  await page.locator('.detail').getByRole('link', { name: 'Pipeline' }).click()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('heading', { name: 'Upcoming' })).toBeVisible()
})

test('the next account sees nothing of the last one, not even for a moment', async ({ page }) => {
  await logIn(page, { fading: true })
  await expect(page.locator('.app-card').first()).toBeVisible()
  await page.getByRole('button', { name: 'Log out' }).click()
  await late(page, '**/api/applications')
  await page.locator('input[type="email"]').fill(EMAIL)
  await page.locator('input[type="password"]').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
  expect(await page.locator('.app-card').count()).toBe(0)
  await expect(page.locator('.app-card').first()).toBeVisible()
})

test('Escape closes the dialog in front, and the one behind it stays', async ({ page }) => {
  await logIn(page, { fading: true })
  await go(page, 'Outreach')
  await page.getByRole('button', { name: 'New email' }).click()
  await page.getByLabel('To (email)').fill('someone@example.com')
  await page.getByLabel('Subject').fill('Hello')
  await page.getByLabel('Message').fill('Hello there')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await page.getByRole('button', { name: 'Delete draft' }).click()
  const [question, email] = [page.getByRole('alertdialog'), page.getByRole('dialog', { name: 'Edit draft' })]
  await expect(question).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(question).toHaveCount(0)
  await expect(email).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(email).toHaveCount(0)
})

test("on a phone, More's sheet closes when you press beside it, and is out of reach while it's closed", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await logIn(page, { fading: true })
  const settings = page.locator('.sheet').getByRole('link', { name: 'Settings' })
  await expect(settings).toBeHidden()
  await page.getByRole('button', { name: 'More' }).click()
  await expect(settings).toBeInViewport()
  await page.mouse.click(200, 150)
  await expect(settings).toBeHidden()
  await expect(page.getByRole('heading', { name: 'Pipeline' })).toBeVisible()
})
