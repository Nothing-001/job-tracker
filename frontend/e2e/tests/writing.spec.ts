// Writing: emails, and what the AI starts from.
import { expect, test } from '@playwright/test'
import { api, late, logIn } from './helpers'

test('a link that names a contact fills in who the email is to, however late the contacts come', async ({ page }) => {
  await logIn(page)
  const { id } = await api(page, 'POST', '/api/contacts', { name: 'Asha Rao', email: 'asha@example.com', relation: 'recruiter' })
  await late(page, '**/api/contacts')
  await page.goto(`/outreach?compose=1&kind=custom&contact=${id}`)
  await expect(page.getByLabel('To (email)')).toHaveValue('')
  await expect(page.getByLabel('To (email)')).toHaveValue('asha@example.com')
  await page.getByLabel('To (name)').fill('Ms Rao') // yours to change
  await page.getByLabel('Subject').fill('Hello')
  await page.getByLabel('Message').fill('A line.')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await expect(page.getByText('Draft saved')).toBeVisible()
  const [draft] = await api(page, 'GET', '/api/outreach/drafts?status=draft')
  expect(draft).toMatchObject({ to_email: 'asha@example.com', to_name: 'Ms Rao', subject: 'Hello', contact_id: id })
})

test('the AI tools start from the resume the application went out with', async ({ page }) => {
  await logIn(page)
  const sent = await api(page, 'POST', '/api/resumes', { name: 'Sent with this one', content: 'Python' })
  const newer = await api(page, 'POST', '/api/resumes', { name: 'Newer', content: 'Go' })
  const app = await api(page, 'POST', '/api/applications', { company: 'Hooli', role: 'SDE', resume_version_id: sent.id })
  await late(page, '**/api/resumes')
  await page.goto(`/applications/${app.id}`)
  await expect(page.locator('.ai-controls select')).toHaveValue(String(sent.id))

  // One without a resume, as Discover adds them, starts from the newest.
  const added = await api(page, 'POST', '/api/applications', { company: 'Pied Piper', role: 'SDE' })
  await page.goto(`/applications/${added.id}`)
  await expect(page.locator('.ai-controls select')).toHaveValue(String(newer.id))
})

test('your facts are kept, and every version with text has a PDF until you attach one of your own', async ({ page }) => {
  await logIn(page)
  await page.goto('/settings?tab=profile')
  await page.getByLabel('What else is true about you, for the AI').fill('I built a tuning tool.')
  await page.getByRole('button', { name: 'Save profile' }).click()
  await expect(page.getByText('Profile saved')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('What else is true about you, for the AI')).toHaveValue('I built a tuning tool.')

  // The page is made by a browser on the server, which this test does without.
  await page.route('**/api/resumes/*/pdf', (route) =>
    route.request().method() === 'GET' ? route.fulfill({ body: '%PDF-1.4', contentType: 'application/pdf' }) : route.continue(),
  )
  const { id } = await api(page, 'POST', '/api/resumes', { name: 'With a name', content: 'ASHA RAO\nDelhi' })
  await page.goto('/resumes')
  const version = page.locator('li.resume', { hasText: 'With a name' })
  await expect(version).toContainText('PDF made from the text')
  const download = page.waitForEvent('download')
  await version.locator('.pdf-row').getByRole('button', { name: 'Download' }).click()
  expect((await download).suggestedFilename()).toBe('Asha Rao Resume.pdf')

  const chooser = page.waitForEvent('filechooser')
  await version.getByRole('button', { name: 'Upload PDF' }).click()
  await (await chooser).setFiles({ name: 'mine.pdf', mimeType: 'application/pdf', buffer: Buffer.from('%PDF-1.4 mine') })
  await expect(version).toContainText('PDF attached')
  await version.getByRole('button', { name: 'Make it from the text instead' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Delete' }).click()
  await expect(version).toContainText('PDF made from the text')
  expect((await api(page, 'GET', '/api/resumes')).find((r: { id: number }) => r.id === id).pdf_path).toBeNull()
})
