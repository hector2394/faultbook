import { expect } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { test, uploadEvidence } from './evidence-fixtures'

test('compare saved batches, inspect a changed result and resolve repeated attempts', async ({
  workspace,
}) => {
  const { page } = workspace
  const meter = { input: 'Read the total', input_id: 'meter' }
  const count = { input: 'Count the meters', input_id: 'count' }
  await uploadEvidence(page, 'before.jsonl', [
    { ...meter, run: 'baseline', error: 'timeout', calls: ['connect', 'timeout'] },
    { ...count, run: 'first', result: 'Four' },
    { ...count, run: 'retry', result: '4' },
  ])
  await uploadEvidence(page, 'after.jsonl', [
    { ...count, run: 'count-new', error: 'no rows' },
    { ...meter, run: 'candidate', result: '42 MWh', calls: ['connect', '42 MWh'] },
  ])
  await page.getByRole('link', { name: 'Compare', exact: true }).click()
  await page.getByRole('combobox', { name: 'Before', exact: true }).selectOption({ index: 1 })
  await page.getByRole('combobox', { name: 'After', exact: true }).selectOption({ index: 1 })
  await expect(page.getByRole('button', { name: 'Unresolved 1' })).toBeVisible()
  await page.getByRole('combobox', { name: /Before attempt/ }).selectOption({ index: 2 })
  await expect(page.getByRole('button', { name: 'Regressed 1' })).toBeVisible()
  await page.getByRole('button', { name: 'Recovered 1' }).click()
  await page.getByText('Compare recorded evidence').click()
  await expect(page.getByText('First changed evidence entry at position 2')).toBeVisible()
  await expect(page.getByText('"42 MWh"', { exact: true })).toBeVisible()
  await page.setViewportSize({ width: 320, height: 680 })
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  await checkLayout(page)
  await page.getByRole('link', { name: '"baseline"' }).click()
  await expect(page.getByText('timeout', { exact: true }).first()).toBeVisible()
  await page.goBack()
  await page.getByRole('link', { name: '"candidate"' }).click()
  await expect(page.getByText('42 MWh', { exact: true }).first()).toBeVisible()
  await page.goBack()
  await expect(page.getByRole('button', { name: 'Recovered 1' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await expect(page.getByRole('button', { name: 'Regressed 1' })).toBeVisible()
})
