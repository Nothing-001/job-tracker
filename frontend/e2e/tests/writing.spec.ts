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
  await api(page, 'POST', '/api/resumes', { name: 'Newer', content: 'Go' })
  const app = await api(page, 'POST', '/api/applications', { company: 'Hooli', role: 'SDE', resume_version_id: sent.id })
  await late(page, '**/api/resumes')
  await page.goto(`/applications/${app.id}`)
  await expect(page.locator('.ai-controls select')).toHaveValue(String(sent.id))
})
