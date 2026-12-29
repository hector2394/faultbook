import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { createMode, test, uploadEvidence } from './evidence-fixtures'

async function choose(page: Page, check: string) {
  await page.getByRole('combobox', { name: /^Check/ }).selectOption({ label: check })
}

async function preview(page: Page) {
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByRole('button', { name: 'Preview exact payload' }).click()
}

test('checks that read a whole run fix their evidence and give a verdict', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  const evidence = page.getByRole('group', { name: 'Evidence fields' })

  await choose(page, 'Measurement matches the tool result')
  await expect(evidence.getByRole('checkbox')).toHaveCount(0)
  await expect(page.getByText('{input} {answer}')).toBeVisible()
  await preview(page)
  await expect(page.getByText('Complete tool results required.')).toBeVisible()

  await choose(page, 'Numbers match the tool results')
  await expect(evidence.getByRole('checkbox')).toHaveCount(0)
  await expect(page.getByText('{input} {answer}')).toBeVisible()
  await preview(page)
  await expect(page.getByText('Complete tool results required.')).toBeVisible()

  await choose(page, 'Run ends with a reply')
  await expect(evidence.getByRole('checkbox')).toHaveCount(0)
  await preview(page)
  await expect(page.getByText('"check": "reply"').first()).toBeVisible()
  await checkLayout(page)

  await page.getByLabel('Reason for this revision').fill('Catch silent runs')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await page.getByRole('button', { name: 'Freeze revision' }).click()
  await page.getByRole('button', { name: 'Run on 1 development trace' }).click()
  await expect(
    page.getByRole('heading', { name: /Run 1 · Judge #1 · complete · 1\/1/ }),
  ).toBeVisible()

  await choose(page, 'Required text in each field')
  await expect(evidence.getByLabel('Actual answer')).toBeChecked()
  await expect(evidence.getByLabel('Input')).not.toBeChecked()
})
