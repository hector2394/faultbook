import { readFile } from 'node:fs/promises'
import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { test, uploadEvidence } from './evidence-fixtures'

async function review(page: Page, count: number) {
  await expect(page.getByRole('heading', { name: /^Trace #/ })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Input', exact: true })).toBeVisible()
  if (await page.getByText('Report kWh', { exact: true }).isVisible()) {
    await page.keyboard.press('f')
    await page.getByLabel('First problem').fill('Private observation')
    await page.getByText('Save failure').click()
  } else {
    await expect(page.getByText('Report MWh', { exact: true })).toBeVisible()
    await page.keyboard.press('p')
  }
  await expect(
    page.getByText(count + ' done · 0 deferred · ' + (2 - count) + ' untouched'),
  ).toBeVisible()
}

test('revisit a reviewed pair, export just the rule and require decisions after a revision', async ({
  workspace: { page },
}) => {
  const small = { input: 'Report kWh', input_id: 'small' }
  const large = { input: 'Report MWh', input_id: 'large' }
  await uploadEvidence(page, 'original.jsonl', [
    { ...small, result: '12', run: 'a' },
    { ...large, result: '12 MWh', run: 'b' },
  ])
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await review(page, 1)
  await expect(page.getByText('2 / 2', { exact: true })).toBeVisible()
  await review(page, 2)
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await page.getByRole('link', { name: 'Regression pairs' }).click()
  await page.getByRole('button', { name: 'New pair' }).click()
  await page.getByRole('combobox', { name: 'Reviewed failure' }).selectOption({ index: 1 })
  await page.getByRole('combobox', { name: 'Passing contrast' }).selectOption({ index: 1 })
  await page.getByLabel('Decision rule').fill('Include the requested unit.')
  await page.getByLabel('What must improve?').fill('Include kWh.')
  await page.getByLabel('What must keep working?').fill('Preserve MWh.')
  await page.getByRole('button', { name: 'Save pair' }).click()
  await page.getByRole('button', { name: 'Preview export' }).click()
  const file = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Download rule' }).click()
  const fields = JSON.parse(await readFile(await (await file).path(), 'utf8'))
  expect(fields).toEqual({
    id: expect.stringMatching(/^[a-f0-9]{32}$/),
    revision: 1,
    selection: 'challenge',
    rule: 'Include the requested unit.',
    repair: 'Include kWh.',
    preserve: 'Preserve MWh.',
  })
  await page.getByText('Run both inputs locally').click()
  await expect(page.getByText('--pair ' + fields.id, { exact: false })).toBeVisible()
  await uploadEvidence(page, 'later.jsonl', [
    { ...large, result: '12 MWh', run: 'd' },
    { ...small, result: '12 kWh', run: 'c' },
  ])
  await page.getByRole('link', { name: 'Regression pairs' }).click()
  await page.getByRole('combobox', { name: 'Later batch' }).selectOption({ index: 1 })
  await page.getByRole('button', { name: 'Open check' }).click()
  await expect(page.getByText('12 kWh', { exact: true })).toBeVisible()
  await page.getByRole('combobox', { name: 'Repair decision' }).selectOption('Pass')
  await page.getByRole('combobox', { name: 'Preserve decision' }).selectOption('Pass')
  await page.getByRole('button', { name: 'Save both decisions' }).click()
  await expect(page.getByText(/Current · Revision 1/)).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Revise rule' }).click()
  await page.getByLabel('What must improve?').fill('Include kWh to one decimal.')
  const reason = page.getByLabel('Reason for this revision')
  await reason.fill('   ')
  await page.getByRole('button', { name: 'Save revision' }).click()
  await expect(reason).toBeFocused()
  await reason.fill('Private rounding note.')
  await page.getByRole('button', { name: 'Save revision' }).click()
  await expect(page.getByText(/Historical · Revision 1/)).toBeVisible()
  await expect(page.getByText('Rule revised. Review both outcomes again.')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Private rounding note.')).toBeVisible()
  await page.getByRole('button', { name: 'Preview export' }).click()
  await expect(page.locator('article pre').first()).not.toContainText('Private rounding note.')
  const revision = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Download rule' }).click()
  expect(JSON.parse(await readFile(await (await revision).path(), 'utf8'))).toEqual({
    ...fields,
    revision: 2,
    repair: 'Include kWh to one decimal.',
  })
  await page.setViewportSize({ width: 360, height: 800 })
  await checkLayout(page)
  await page.getByRole('button', { name: 'Revise rule' }).click()
  await page.getByLabel('What must keep working?').fill('Keep the original MWh value.')
  await reason.fill('Clarify the expected unit.')
  await page.getByRole('button', { name: 'Save revision' }).click()
  await expect(page.getByText('Clarify the expected unit.')).toBeVisible()
  await page.getByText('Previous rules').click()
  await expect(page.getByText('Private rounding note.')).toBeVisible()
  await checkLayout(page)
})
