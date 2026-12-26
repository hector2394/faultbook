import { expect } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { test, uploadEvidence } from './evidence-fixtures'

test('local opt-in counts confirmed imports once and respects opt-out in another tab', async ({
  workspace: { page, openTab },
}) => {
  const saved = () => page.evaluate(() => localStorage.getItem('faultbook.local.activity.v1'))
  await uploadEvidence(page, 'untracked.jsonl', { input: 'Meter', run: 'one', result: '8' })
  expect(await saved()).toBeNull()
  await page.getByRole('button', { name: 'Help & activity' }).click()
  await page.getByRole('button', { name: 'Count activity here' }).click()
  await page.getByRole('button', { name: 'Close dialog' }).click()
  await uploadEvidence(page, 'private.jsonl', { input: 'Reading', run: 'two', result: '12' })
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
  expect(JSON.parse((await saved())!)).toEqual({ loads: 2, imports: 1 })
  const other = await openTab()
  await other.getByRole('button', { name: 'Help & activity' }).click()
  await expect(other.getByRole('dialog')).toContainText('Confirmed imports')
  await checkLayout(other)
  await other.getByRole('button', { name: 'Turn off and erase counts' }).click()
  await uploadEvidence(page, 'untracked-again.jsonl', {
    input: 'Power',
    run: 'three',
    result: '22',
  })
  expect(await saved()).toBeNull()
})

test('the issue link has no project details even after an import', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'unshared.jsonl', {
    input: 'Unshared note',
    run: 'two',
    result: 'test',
  })
  await page.getByRole('button', { name: 'Help & activity' }).click()
  const dialog = page.getByRole('dialog')
  const link = dialog.getByRole('link', { name: 'Give feedback on GitHub' })
  await expect(link).toHaveAttribute(
    'href',
    'https://github.com/hector2394/faultbook/issues/new?template=review.yml',
  )
  await expect(link).toHaveAttribute('rel', /noreferrer/)
  await expect(dialog).toContainText('Version ')
  await expect(dialog).not.toContainText('unshared.jsonl')
  await expect(dialog).not.toContainText('Unshared note')
})
