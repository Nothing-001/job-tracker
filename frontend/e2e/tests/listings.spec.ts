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

test('pay that only another site states looks settled, says where it is from, and leaves room for what you know', async ({ page }) => {
  const note = 'Stated on jobblog.example: “₹5.5L–₹6.5L”'
  const pay = { words: '₹5.5–6.5 LPA', estimate: null, note, rests_on: 'Pay is stated on jobblog.example: “₹5.5L–₹6.5L”, not in this posting.', source: 'listing' }
  const job = await listedJob(page, { pay }, { pay })
  await expect(job.locator('.pay-stated')).toHaveText('₹5.5–6.5 LPA')
  await job.getByRole('button', { name: 'Details' }).click()
  await expect(job).toContainText('Pay is stated on jobblog.example: “₹5.5L–₹6.5L”, not in this posting.') // a phone shows no tooltips
  await expect(job.getByRole('button', { name: 'I know the pay' })).toBeVisible()
})

test("an estimate says that it's one, whose it is, and what it rests on", async ({ page }) => {
  const rests_on = "Pay is the AI's estimate, low confidence: fresher, next to other companies' known pay"
  const pay = { words: '₹8–12 LPA', estimate: 'AI est.', note: "AI estimate: fresher, next to other companies' known pay", rests_on, source: 'ai' }
  const job = await listedJob(page, { pay }, { pay })
  await expect(job.locator('.pay-estimate')).toHaveText('≈ ₹8–12 LPA AI est.')
  await job.getByRole('button', { name: 'Details' }).click()
  await expect(job).toContainText(rests_on)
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

const NOTHING_YET = {
  state: 'none', note: '', asks: false, filled: 0, needs_input: [], left_alone: [], open: [], busy: false, tried: [], drafts: [], trouble: '', written: [],
  ai_rule: '', by_ai: [], put_in: {}, posting_url: null, open_url: null, error: null,
}

/** An application whose form can be filled in, as on the laptop. Returns its id. */
async function fillable(page: Page, job_url: string): Promise<number> {
  const { id } = await api(page, 'POST', '/api/applications', { company: 'Acme', role: 'Software Engineer', job_url })
  await page.route('**/api/autofill/status', (route) =>
    route.fulfill({ json: { enabled: true, playwright_installed: true, is_owner: true, browser: 'msedge' } }))
  return id
}

test('a form that only a listing leads to says so, and is filled in once you say that it is theirs', async ({ page }) => {
  const FORM = 'https://docs.google.com/forms/d/e/1FAIpQLSc3K8zCRIt7hN5y8cIlTd/viewform'
  const job = await listedJob(page, {}, { twin_url: FORM, can_find_own: false, unproven_form: true })
  await expect(job.getByText('Unconfirmed form')).toBeVisible()
  await expect(page.locator('.posting').nth(1).getByText('Unconfirmed form')).toHaveCount(0)
  await job.getByRole('button', { name: 'Details' }).click()
  await expect(job).toContainText("Anybody can make such a form, so check that it's Acme's before you type anything into it.") // a phone shows no tooltips

  const id = await fillable(page, FORM)
  await page.route(`**/api/applications/${id}`, async (route) => route.fulfill({ json: { ...(await (await route.fetch()).json()), unproven_form: true } }))
  let now: object = { ...NOTHING_YET, state: 'waiting', note: "Is this form really Acme's? Only a listing of the job leads here.", asks: true }
  await page.route(`**/api/applications/${id}/autofill`, (route) =>
    route.fulfill({ json: route.request().method() === 'POST' ? { started: true, message: 'A browser window is opening.', warnings: [] } : now }))
  await page.route(`**/api/applications/${id}/autofill/go-on`, (route) => {
    now = { ...NOTHING_YET, state: 'filled', filled: 5 }
    return route.fulfill({ json: { ...NOTHING_YET, state: 'looking' } })
  })
  await page.goto(`/applications/${id}`)
  await expect(page.locator('.facts').first()).toContainText('Anybody can make such a form')
  await page.getByRole('button', { name: 'Fill application' }).click()
  const card = page.locator('.autofill-card')
  await expect(card).toContainText("Your turn: Is this form really Acme's?")
  await card.getByRole('button', { name: "It's theirs, fill it in" }).click()
  await expect(card).toContainText('Filled 5 fields so far')
  await expect(card.getByRole('button', { name: "It's theirs, fill it in" })).toHaveCount(0)
})

test('the AI writes the long answers into the form, and the others wait for you to read, change and put in', async ({ page }) => {
  await logIn(page)
  const id = await fillable(page, LISTING)
  const project = { id: 4, question: 'Describe a project', options: [], long: true, most: 0, coming: true }
  const why = { id: 1, question: 'Why do you want to work at Acme?', options: [], long: true, most: 300, coming: false }
  const python = { id: 2, question: 'Do you have experience with Python?', options: ['Yes', 'No'], long: false, most: 0, coming: false }
  const rating = { id: 3, question: 'Codeforces rating', options: [], long: false, most: 0, coming: false }
  const asked = { ...NOTHING_YET, state: 'filled', filled: 7, needs_input: ['Codeforces rating *', 'I confirm that this is true *'], open: [project, why, python, rating], busy: true }
  let now: object = asked
  const approved: unknown[] = []
  await page.route(`**/api/applications/${id}`, async (route) => route.fulfill({ json: { ...(await (await route.fetch()).json()), filling: true } }))
  await page.route(`**/api/applications/${id}/autofill`, (route) => route.fulfill({ json: now }))
  await page.route(`**/api/applications/${id}/autofill/drafts`, (route) => {
    now = asked
    return route.fulfill({ json: now })
  })
  await page.route(`**/api/applications/${id}/autofill/answers`, (route) => {
    approved.push(route.request().postDataJSON())
    return route.fulfill({ json: now })
  })
  await page.goto(`/applications/${id}`) // the window is still open, so the card is there without pressing anything
  const card = page.locator('.autofill-card')
  await expect(card).toContainText('Filled 7 fields so far')
  await expect(card.getByText('Codeforces rating')).toHaveCount(1) // each question is in one place only
  await expect(card.getByText('I confirm that this is true *')).toHaveCount(1)
  await expect(card).toContainText('The AI is writing answers. Long ones go into the form by themselves:Describe a project')

  now = { ...asked, busy: false, trouble: "Claude's limit is reached", open: [{ ...project, coming: false }, why, python, rating] }
  await expect(card).toContainText("The AI couldn't answer: Claude's limit is reached")
  await card.getByRole('button', { name: 'Let the AI try' }).click()
  await expect(card).toContainText('The AI is writing answers.')

  now = { ...asked, busy: false, filled: 8, open: [why, python, rating], tried: [1, 2, 3, 4],
    written: [{ question: 'Describe a project', answer: 'I built a compiler in C++.', quote: 'Built a compiler in C++' }],
    drafts: [{ id: 4, answer: 'I built a compiler in C++.', quote: 'Built a compiler in C++', unbacked: [], backup: false, doubt: '' },
      { id: 1, answer: 'I like your compilers, as at Initech.', quote: 'Built a compiler in C++', unbacked: ['Initech'], backup: true, doubt: 'You never worked at Initech.' },
      { id: 2, answer: 'Yes', quote: 'Languages: Python, C++', unbacked: [], backup: false, doubt: '' }] }
  await expect(card).toContainText('Written by the AI, from your resume and your facts, and in the form already (outlined in blue). Read it there before you submit:Describe a project')
  await expect(card).toContainText('I built a compiler in C++.')
  await expect(card).toContainText('Not on your resume or in your facts: Initech.')
  await expect(card.getByText('A free backup wrote this, not Claude.')).toHaveCount(1)
  await expect(card.getByText('On a second look:')).toHaveText('On a second look: You never worked at Initech.')
  await expect(card).toContainText('Neither your resume nor your facts say an answer to:Codeforces rating')
  await expect(card.getByRole('button', { name: 'Let the AI try' })).toHaveCount(0)
  expect(approved).toEqual([]) // what waits for you goes in only once you've put it in

  const answer = card.getByLabel('Why do you want to work at Acme?')
  await answer.fill('Compilers. '.repeat(30))
  await expect(card).toContainText('The form takes 300 characters here, and this has 330. Shorten it first.')
  await expect(card.locator('.open-question', { hasText: 'Acme' }).getByRole('button', { name: 'Put it in' })).toBeDisabled()
  await answer.fill('I like your compilers.')
  await page.waitForTimeout(2500) // the window reports every two seconds, and leaves what you're writing alone
  await expect(answer).toHaveValue('I like your compilers.')
  await card.locator('.open-question', { hasText: 'Acme' }).getByRole('button', { name: 'Put it in' }).click()
  await expect(card).toContainText('On its way into the form…')
  expect(approved).toEqual([{ id: 1, answer: 'I like your compilers.' }])
  now = { ...now, filled: 8, open: [python, rating], put_in: { 1: 'in' } }
  await expect(answer).toHaveCount(0)
  await card.getByRole('button', { name: 'Put it in' }).click()
  now = { ...now, put_in: { 1: 'in', 2: "The form didn't take it. Copy it there yourself." } }
  await expect(card).toContainText("The form didn't take it. Copy it there yourself.")
  await expect(card.getByRole('button', { name: 'Put it in' })).toBeEnabled()

  now = { ...NOTHING_YET, state: 'filled', filled: 7, needs_input: ['Why Acme? *'], ai_rule: 'Please do not use AI tools in your application.' }
  await expect(card).toContainText('Acme has a rule about AI: “Please do not use AI tools in your application.” So Job Tracker puts in no answers by the AI')
  await expect(card).toContainText('If an AI helped with your resume, that counts, too.') // the app can't know that
  await expect(card).not.toContainText('From before it said so')
  await expect(card.getByRole('button', { name: /^Put|^Let/ })).toHaveCount(0)
  now = { ...now, by_ai: ['Cover letter', 'Resume *'] } // on an earlier page, which didn't say so
  await expect(card).toContainText('From before it said so, this is in: Cover letter, Resume *. Put your own there.')
})

test('while the window fills in a form, the page says what it is doing and when it is your turn', async ({ page }) => {
  await logIn(page)
  const id = await fillable(page, LISTING)
  let now: object = NOTHING_YET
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
