import { readFile } from 'node:fs/promises'
import { expect, type Page } from '@playwright/test'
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
  await expect(page.getByText(/every input in the totals/i)).toBeVisible()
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

async function openToolComparison(page: Page, missingCall: boolean) {
  const traces = await readFile(
    new URL('../../../examples/quickstart/spans.jsonl', import.meta.url),
    'utf8',
  )
  for (const [index, raw] of traces.trim().split('\n').entries()) {
    const trace = JSON.parse(raw)
    const spans = trace.resourceSpans[0].scopeSpans[0].spans
    spans[0].attributes.push({ key: 'case_study.question_id', value: { stringValue: 'delta' } })
    if (missingCall && index === 1) spans.splice(1, 1)
    await page.getByRole('link', { name: 'Import', exact: true }).click()
    if (index) await page.getByRole('button', { name: 'Import another file' }).click()
    await page.getByRole('textbox', { name: /^Source/ }).fill('fictional-delta')
    await page.getByLabel('Execution file', { exact: true }).setInputFiles({
      name: 'run-' + index + '.jsonl',
      mimeType: 'application/x-ndjson',
      buffer: Buffer.from(JSON.stringify(trace)),
    })
    await page.getByRole('button', { name: 'Check file format' }).click()
    await page.getByRole('button', { name: 'Confirm import' }).click()
    await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
  }
  await page.getByRole('link', { name: 'Compare', exact: true }).click()
  await page.getByRole('combobox', { name: 'Before', exact: true }).selectOption({ index: 1 })
  await page.getByRole('combobox', { name: 'After', exact: true }).selectOption({ index: 1 })
  await page.getByText('Compare recorded evidence').click()
}

test('withhold the first difference when a requested call was never recorded', async ({
  workspace: { page },
}) => {
  await openToolComparison(page, true)
  await expect(page.getByText(/No comparable ordered evidence/)).toBeVisible()
  await expect(page.locator('[data-span]')).toHaveCount(0)
})

test('open both calls at the first changed tool result using the fictional walkthrough', async ({
  workspace: { page },
}) => {
  await openToolComparison(page, false)
  await expect(page.getByText('First changed tool result at position 2')).toBeVisible()
  const calls = page.locator('details[open][data-span]')
  await expect(calls).toHaveCount(2)
  await expect(calls.getByText('Result', { exact: true })).toHaveCount(2)
  await expect(calls.getByText('Arguments', { exact: true })).toHaveCount(2)
  await expect(calls.first()).toContainText('42')
  await expect(calls.last()).toContainText('"rows":[]')
  await page.setViewportSize({ width: 320, height: 680 })
  await checkLayout(page)
})
