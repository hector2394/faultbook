import { expect } from '@playwright/test'
import { itemLinks, test, uploadEvidence } from './evidence-fixtures'

test('searches development previews and keeps the selected filter on return', async ({
  workspace: { page },
}) => {
  const row = { input: 'Meter reading', run: 'meter-1', result: '8' }
  await uploadEvidence(page, 'first.jsonl', row)
  await uploadEvidence(page, 'second.jsonl', { ...row, result: '10' })
  await uploadEvidence(page, 'third.jsonl', { input: 'Other input', run: 'meter-2', result: '9' })
  await itemLinks(page, 2)
  const links = page.getByRole('list', { name: 'Executions' }).getByRole('link')
  await page.keyboard.press('j')
  await expect(links.first()).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(links.last()).toBeFocused()
  await page.keyboard.press('k')
  await expect(links.first()).toBeFocused()
  const search = page.getByRole('searchbox')
  await search.fill('meter')
  await page.getByLabel('Filter executions').selectOption('conflict')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(links).toHaveCount(1)
  await expect(links).toContainText('Meter reading')
  await expect(links).toContainText('Conflict')
  await links.press('Enter')
  await page.getByRole('link', { name: 'Back to items' }).click()
  await expect(search).toHaveValue('meter')
  await expect(links).toHaveCount(1)
  await search.fill('absent')
  await search.press('Enter')
  await expect(page.getByText('No matching executions on this page.')).toBeVisible()
})

test('the page source does not call workspace data fictional', async ({ workspace: { page } }) => {
  const descriptions = page.locator('meta[name="description"], meta[property="og:description"]')
  await expect(descriptions).toHaveCount(2)
  for (const description of await descriptions.all())
    await expect(description).not.toHaveAttribute('content', /fictional/)
})
