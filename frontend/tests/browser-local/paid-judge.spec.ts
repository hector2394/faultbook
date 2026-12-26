import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { createMode, test, uploadEvidence } from './evidence-fixtures'

async function approve(page: Page, requests: string) {
  const cost = page.getByRole('region', { name: 'Approve the cost' })
  await expect(cost.getByRole('heading')).toContainText(requests)
  await expect(cost).toContainText('Nothing has been sent yet')
  await expect(cost).toContainText('api.openai.com')
  await cost.getByRole('button', { name: 'Approve and send' }).click()
  await expect(cost).toHaveCount(0)
}

async function fillPlan(page: Page) {
  await page.getByLabel('Which inputs should the result describe?').fill('Synthetic readings')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('Highest acceptable miss rate (%)').fill('20')
  await page.getByLabel('Highest acceptable false alarm rate (%)').fill('10')
  await confirmInputs(page)
}

async function confirmInputs(page: Page) {
  await page.getByLabel('The judge may read these JSONL fields').check()
  await page.getByLabel('I will label every input').check()
}

async function freezePaidJudge(page: Page) {
  await page.getByRole('combobox', { name: /^Check/ }).selectOption({ label: 'Model judge' })
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByLabel('Reason for this revision').fill('Let a model read the units')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await page.getByRole('button', { name: 'Freeze revision' }).click()
}

const reserved = (key: number) => ({
  input: `Reserved ${key}`,
  run: `reserved-${key}`,
  result: '8 metres',
})

test('a configured free model previews the selected evidence and requires approval', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await page.getByRole('combobox', { name: /^Check/ }).selectOption({ label: 'Model judge' })
  await page.getByRole('combobox', { name: 'Model', exact: true }).selectOption({
    label: 'Workstation · lab/meter:3 · No charge',
  })
  await expect(page.getByText('Destination http://127.0.0.1:8000/verdict')).toBeVisible()
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByRole('button', { name: 'Preview exact request' }).click()
  await expect(page.getByText('"model": "lab/meter:3"').first()).toBeVisible()
  await expect(page.getByText('"answer": "8 metres"').first()).toBeVisible()
  await page.getByLabel('Reason for this revision').fill('Test the local judge')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await page.getByRole('button', { name: 'Freeze revision' }).click()
  await page.getByRole('button', { name: 'See the cost for 1 development trace' }).click()
  const approval = page.getByRole('region', { name: 'Approve the cost' })
  await expect(approval).toContainText('1 request · no charge')
  await expect(approval).toContainText('http://127.0.0.1:8000/verdict')
  await expect(approval).not.toContainText('OpenAI')
  await expect(approval.getByLabel('Monthly limit (USD)')).toHaveCount(0)
  await checkLayout(page)
  await page.setViewportSize({ width: 390, height: 844 })
  await checkLayout(page)
  await approval.getByRole('button', { name: 'Approve and send' }).click()
  await expect(
    page.getByRole('heading', { name: /Run 1 · Judge #1 · complete · 1\/1/ }),
  ).toBeVisible()
})

test('a paid judge sends nothing until its cost is approved', async ({ workspace: { page } }) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await page.getByRole('combobox', { name: /^Check/ }).selectOption({ label: 'Model judge' })
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByRole('button', { name: 'Preview exact request' }).click()
  await expect(page.getByText('"model": "gpt-5.4-mini-2026-03-17"').first()).toBeVisible()
  await expect(page.getByText('"store": false')).toBeVisible()
  await page.getByLabel('Reason for this revision').fill('Let a model read the units')
  await page.getByRole('button', { name: 'Save draft' }).click()
  await page.getByRole('button', { name: 'Freeze revision' }).click()

  await page.getByRole('button', { name: 'See the cost for 1 development trace' }).click()
  const cost = page.getByRole('region', { name: 'Approve the cost' })
  await expect(cost.getByRole('heading')).toContainText('1 paid request · at most $0.00')
  await expect(cost.getByRole('button', { name: 'Approve and send' })).toBeDisabled()
  await expect(cost).toContainText('Set a monthly budget to continue')
  await checkLayout(page)
  await cost.getByLabel('Monthly limit (USD)').fill('5')
  await cost.getByLabel('Already spent outside faultbook this month (USD)').fill('5')
  await cost.getByRole('button', { name: 'Save budget' }).click()
  await expect(cost).toContainText('more than what is left this month')
  await cost.getByText('$0.00 left').click()
  await cost.getByLabel('Already spent outside faultbook this month (USD)').fill('1')
  await cost.getByRole('button', { name: 'Save budget' }).click()
  await expect(cost).toContainText('$4.00 left')
  await approve(page, '1 paid request')
  await expect(
    page.getByRole('heading', { name: /Run 1 · Judge #1 · complete · 1\/1/ }),
  ).toBeVisible()

  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
  await page.getByRole('link', { name: 'Import inputs' }).click()
  await uploadEvidence(
    page,
    'reserved.jsonl',
    ['8 metres', '8'].map((result, i) => ({
      input: `Reserved ${i}`,
      run: `reserved-${i}`,
      result,
    })),
    'Reserved test',
  )
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
  await fillPlan(page)
  await page.getByRole('button', { name: 'See the cost' }).click()
  await checkLayout(page)
  await page.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByLabel('Which inputs should the result describe?')).toHaveValue(
    'Synthetic readings',
  )
  await page.getByRole('button', { name: 'See the cost' }).click()
  await approve(page, '2 paid requests')
  await expect(page.getByRole('button', { name: 'Open input 1' })).toBeVisible()
})

test('a refused price disappears and the page shows what changed', async ({
  workspace: { page, openTab },
}) => {
  const cost = page.getByRole('region', { name: 'Approve the cost' })
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezePaidJudge(page)
  const seeCost = page.getByRole('button', { name: 'See the cost for 1 development trace' })
  await seeCost.click()
  await cost.getByLabel('Monthly limit (USD)').fill('5')
  await cost.getByLabel('Already spent outside faultbook this month (USD)').fill('0')
  await cost.getByRole('button', { name: 'Save budget' }).click()
  await expect(cost).toContainText('$5.00 left')

  const other = await openTab()
  await other.getByRole('link', { name: 'Review', exact: true }).click()
  await other.getByRole('button', { name: 'Judges', exact: true }).click()
  await other.getByRole('button', { name: 'See the cost for 1 development trace' }).click()
  await approve(other, '1 paid request')
  await expect(other.getByRole('heading', { name: /Run 1 · .* · complete/ })).toBeVisible()
  await cost.getByRole('button', { name: 'Approve and send' }).click()
  await expect(page.getByRole('alert')).toContainText('Approve the current cost')
  await expect(cost).toHaveCount(0)
  await expect(seeCost).toBeEnabled()

  await other.getByRole('link', { name: 'Items', exact: true }).click()
  await uploadEvidence(other, 'first.jsonl', reserved(1), 'Reserved test')
  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
  await fillPlan(page)
  await uploadEvidence(other, 'second.jsonl', reserved(2), 'Reserved test')
  await page.getByRole('button', { name: 'See the cost', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('The reserved inputs changed')
  await expect(cost).toHaveCount(0)
  await expect(page.getByRole('heading', { name: /on 2 reserved inputs/ })).toBeVisible()
  await confirmInputs(page)
  await page.getByRole('button', { name: 'See the cost', exact: true }).click()
  await approve(page, '2 paid requests')
  await expect(page.getByRole('button', { name: 'Open input 1' })).toBeVisible()
})

test('a price disappears with the choices it was based on', async ({
  workspace: { page, openTab },
}) => {
  const cost = page.getByRole('region', { name: 'Approve the cost' })
  const seeCost = page.getByRole('button', { name: 'See the cost for 1 development trace' })
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezePaidJudge(page)
  await seeCost.click()
  await expect(cost).toContainText('Set a monthly budget to continue')

  const other = await openTab()
  await other.getByRole('link', { name: 'Review', exact: true }).click()
  await other.getByRole('button', { name: 'Judges', exact: true }).click()
  await other.getByRole('button', { name: 'See the cost for 1 development trace' }).click()
  await other.getByLabel('Monthly limit (USD)').fill('5')
  await other.getByLabel('Already spent outside faultbook this month (USD)').fill('0')
  await other.getByRole('button', { name: 'Save budget' }).click()
  await expect(other.getByText('$5.00 left')).toBeVisible()
  await seeCost.click()
  await expect(cost).toContainText('$5.00 left')

  await page.getByLabel('Approve selected JSONL fields').uncheck()
  await expect(cost).toHaveCount(0)
  await page.getByRole('button', { name: 'Discard' }).click()
  await page.getByLabel('Reason for this revision').fill('Another reason')
  await expect(cost).toHaveCount(0)
  await page.getByRole('button', { name: 'Discard' }).click()

  await seeCost.click()
  await expect(cost).toBeVisible()
  await page.route('**/api/judges', (route) =>
    route.fulfill({ status: 503, json: { detail: 'project_busy' } }),
  )
  await seeCost.click()
  await expect(page.getByRole('alert')).toContainText('Another save is still running')
  await expect(cost).toHaveCount(0)
})

test('two paid judges need enough budget for both quotes', async ({ workspace: { page } }) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezePaidJudge(page)
  await page.getByLabel('Instructions').fill('Check whether the answer includes the unit.')
  await page.getByLabel('Reason for this revision').fill('Compare models')
  await page.getByText('Save draft').click()
  await page.getByText('Freeze revision').click()
  await expect(page.getByRole('heading', { name: 'Judge #2 · Frozen' })).toBeVisible()
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await uploadEvidence(page, 'reserved.jsonl', reserved(1), 'Reserved test')
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
  await page.getByLabel('Compare with').selectOption('1')
  await page.getByLabel('Which inputs should the result describe?').fill('Synthetic readings')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('Highest acceptable miss rate (%)').fill('20')
  await page.getByLabel('Highest acceptable false alarm rate (%)').fill('10')
  await page.getByLabel('Both judges may read these JSONL fields').check()
  await page.getByLabel('I will label every input').check()
  const seeCost = page.getByRole('button', { name: 'See the cost' })
  const cost = page.getByRole('region', { name: 'Approve the cost' })
  const send = cost.getByRole('button', { name: 'Approve and send' })
  await page.route(
    '**/api/blind-tests',
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 })
      const state = await response.json()
      await route.fulfill({
        response,
        json: {
          ...state,
          quote: { ...state.quote, maximum: 3000000 },
          comparison_quote: { ...state.comparison_quote, maximum: 3000000 },
        },
      })
    },
    { times: 1 },
  )
  await seeCost.click()
  await expect(cost).toContainText('$6.00 combined')
  await expect(cost.getByRole('heading', { name: /^Judge #/ })).toHaveCount(2)
  const limit = cost.getByLabel('Monthly limit (USD)')
  await limit.fill('5')
  await cost.getByLabel('Already spent outside faultbook this month (USD)').fill('0')
  await cost.getByRole('button', { name: 'Save budget' }).click()
  await expect(cost).toContainText('more than what is left this month')
  await expect(send).toBeDisabled()
  await cost.getByRole('button', { name: 'Cancel' }).click()
  await seeCost.click()
  await send.click()
  await expect(page.getByRole('button', { name: 'Open input 1' })).toBeVisible()
})
