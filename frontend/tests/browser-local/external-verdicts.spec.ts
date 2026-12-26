import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { test, uploadEvidence } from './evidence-fixtures'

async function importGrades(page: Page, entries: object[]) {
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: 'grades.jsonl',
    mimeType: 'application/x-ndjson',
    buffer: Buffer.from(entries.map((x) => JSON.stringify(x) + '\n').join('')),
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill('synthetic-meter')
  await page.getByRole('button', { name: 'Check file format' }).click()
  await page.getByRole('textbox', { name: /^Synthetic JSON template/ }).fill(
    JSON.stringify({
      id: 'sample',
      vars: { case_id: 'case', question: 'question' },
      response: { output: 'example' },
      gradingResult: { pass: true },
      grader: 'sample',
      grader_error: null,
    }),
  )
  await page.getByText('External judge (optional)').click()
  for (const [label, pointer] of Object.entries({
    Input: '/vars/question',
    'Input ID': '/vars/case_id',
    'Execution ID': '/id',
    'Actual response': '/response/output',
    'External verdict': '/gradingResult/pass',
    'Grader error': '/grader_error',
    'Grader version': '/grader',
  }))
    await page.getByLabel(label, { exact: true }).fill(pointer)
  await page.getByLabel('Confirm actual response', { exact: true }).check()
  await page.getByRole('button', { name: 'Validate full file' }).click()
  await page.getByRole('button', { name: 'Confirm import' }).click()
  await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
}

test('blindly review a Promptfoo-style export before revealing the external verdicts', async ({
  workspace: { page },
}) => {
  const version = 'meter-check-v2-🔬'
  const testInput = { vars: { case_id: 'one', question: 'Report the reading' }, grader: version }
  const entries = [
    {
      ...testInput,
      id: 'answer-a',
      response: { output: '14 MWh' },
      gradingResult: { pass: false },
    },
    {
      ...testInput,
      id: 'answer-b',
      response: { output: '14 megawatt hours' },
      success: false,
      gradingResult: null,
    },
    {
      ...testInput,
      id: 'answer-c',
      response: { output: '14 megawatt hours' },
      gradingResult: null,
      grader_error: 'Private error details',
    },
  ]
  await importGrades(page, entries)
  await page.getByRole('link', { name: 'Verdicts', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Reveal verdicts' })).toBeDisabled()
  await expect(page.getByText(version)).toHaveCount(0)
  await page.getByRole('link', { name: 'Review', exact: true }).first().click()
  for (let i = 1; i <= 3; i++) {
    await expect(page.getByRole('region', { name: 'Actual response' })).toBeVisible()
    await expect(page.getByText(version)).toHaveCount(0)
    await expect(page.getByText('Private error details')).toHaveCount(0)
    await page.getByRole('button', { name: /^Pass\b/ }).click()
    await expect(page.getByText(i + ' done · 0 deferred · ' + (3 - i) + ' untouched')).toBeVisible()
  }
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await page.getByRole('link', { name: 'Verdicts', exact: true }).click()
  await expect(page.getByText(version)).toHaveCount(0)
  await page.getByRole('button', { name: 'Reveal verdicts' }).click()
  await expect(page.getByText('Grader · ' + version)).toBeVisible()
  await expect(page.getByText('1 graded · 1 ungraded · 1 error · 0 excluded')).toBeVisible()
  await expect(page.getByText('False alarms · 1 of 1')).toBeVisible()
  await page.getByText('Grader error', { exact: true }).click()
  await expect(page.getByText('Private error details')).toBeVisible()
  await page.setViewportSize({ width: 360, height: 800 })
  await checkLayout(page)
})

test('a reused execution ID excludes only the grade for the discarded answer', async ({
  workspace: { page },
}) => {
  const vars = { case_id: 'one', question: 'Report the reading' }
  const grade = { vars, grader: 'units', gradingResult: { pass: false } }
  await importGrades(page, [
    { ...grade, id: 'answer-a', response: { output: '14 kWh' } },
    { ...grade, id: 'answer-b', response: { output: '14 megawatt hours' } },
  ])
  await uploadEvidence(page, 'correction.jsonl', {
    input: vars.question,
    input_id: vars.case_id,
    run: 'answer-a',
    result: '14 MWh',
  })
  const review = page.getByRole('link', { name: 'Review', exact: true })
  await review.click()
  await page.getByRole('link', { name: 'Review evidence', exact: true }).click()
  const form = page.getByRole('form', { name: 'Actual response conflict' })
  await form.getByRole('listitem').filter({ hasText: '14 MWh' }).getByRole('radio').check()
  await form.getByLabel('Reason', { exact: true }).fill('Verified the units')
  await form.getByRole('button', { name: 'Save decision' }).click()
  await expect(page.getByText('Verified the units', { exact: true })).toBeVisible()
  await review.click()
  const pass = page.getByRole('button', { name: /^Pass\b/ })
  await expect(page.getByRole('region', { name: 'Actual response' })).toContainText('14 MWh')
  await pass.click()
  await expect(page.getByText('1 done · 0 deferred · 1 untouched')).toBeVisible()
  await pass.click()
  await expect(page.getByText('2 done · 0 deferred · 0 untouched')).toBeVisible()
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await page.getByRole('link', { name: 'Verdicts', exact: true }).click()
  await page.getByRole('button', { name: 'Reveal verdicts' }).click()
  await expect(page.getByText('1 graded · 0 ungraded · 0 errors · 1 excluded')).toBeVisible()
  await expect(page.getByText('False alarms · 1 of 1')).toBeVisible()
  await expect(page.getByRole('row', { name: '"answer-a" Pass Excluded Fail units' })).toBeVisible()
  await expect(page.getByRole('row', { name: '"answer-b" Pass Fail units' })).toBeVisible()
  await page.setViewportSize({ width: 360, height: 800 })
  await checkLayout(page)
})
