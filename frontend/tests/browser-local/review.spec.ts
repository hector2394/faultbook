import { expect } from '@playwright/test'
import { test, uploadEvidence } from './evidence-fixtures'

test('review saves failure notes and keeps mode decisions separate after reload', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter reading', run: 'one', result: '8' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(page.getByText('Meter reading', { exact: true })).toBeVisible()
  await page.keyboard.press('f')
  await expect(page.getByText('Save failure')).toBeDisabled()
  const modes = page.getByRole('button', { name: 'Failure modes' })
  await expect(modes).toBeDisabled()
  await page.getByLabel('First problem').fill('Missing units')
  await page.goBack()
  await expect(page.getByLabel('First problem')).toHaveValue('Missing units')
  await page.getByText('Save failure').click()
  await expect(page.getByText('Saved · Fail')).toBeVisible()
  await page.getByText('Group notes').click()
  await page.getByText('New mode').click()
  for (const [label, value] of Object.entries({
    Name: 'Units',
    Definition: 'Units are missing',
    'Decision rule': 'Require a unit',
    'Pass example': '8 m',
    'Fail example': '8',
  })) {
    await page.getByLabel(label, { exact: true }).fill(value)
  }
  await page.getByText('Save mode').click()
  await page.getByLabel('Target mode').selectOption({ label: 'Units' })
  await page.getByLabel('Missing units').check()
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText(/Revision 1 · 1 note/)).toBeVisible()
  await modes.click()
  await expect(page.getByText('Require a unit')).toBeVisible()
  await page.keyboard.press('p')
  await expect(page.getByText('Saved · Present')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Saved · Present')).toBeVisible()
  await page.getByRole('button', { name: 'Outcome', exact: true }).click()
  await expect(page.getByText('Missing units').first()).toBeVisible()
  await page.keyboard.press('u')
  await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
})
