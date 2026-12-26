import { expect, type Page } from '@playwright/test'
import { checkLayout } from '../browser/checks'
import { createMode, test, uploadEvidence } from './evidence-fixtures'

async function openBlindTests(page: Page) {
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
}

async function freezeJudge(page: Page) {
  await page.getByLabel('Required text', { exact: true }).fill('metres')
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByLabel('Reason for this revision').fill('Require the unit')
  await page.getByText('Save draft').click()
  await page.getByText('Freeze revision').click()
  await expect(page.getByRole('heading', { name: 'Judge #1 · Frozen' })).toBeVisible()
}

async function label(page: Page, position: number) {
  const input = page.getByRole('article', { name: `Input ${position} of 3` })
  const answer = await input.getByRole('region', { name: 'Actual response' }).innerText()
  await expect(page.getByText('Required text absent')).toHaveCount(0)
  const save = page.getByRole('button', { name: 'Save final label' })
  await expect(save).toBeDisabled()
  await page
    .getByRole('radio', { name: /metres|\b9\b/.test(answer) ? 'Absent' : 'Present' })
    .check()
  await save.click()
}

test('a frozen judge is scored on reserved inputs only after the last label', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Freeze a judge first' })).toBeVisible()
  await page.getByRole('button', { name: 'Open Judges' }).click()
  await freezeJudge(page)
  await page.getByRole('button', { name: 'Blind tests', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'No unseen reserved inputs' })).toBeVisible()
  await page.getByRole('link', { name: 'Import inputs' }).click()
  await uploadEvidence(
    page,
    'reserved.jsonl',
    ['8 metres', '8', '9'].map((result, i) => ({
      input: `Reserved question ${i}`,
      run: `reserved-${i}`,
      result,
    })),
    'Reserved test',
  )

  await openBlindTests(page)
  await expect(
    page.getByRole('heading', { name: 'Test judge #1 on 3 reserved inputs' }),
  ).toBeVisible()
  await expect(page.getByText('Reserved question')).toHaveCount(0)
  await checkLayout(page)
  await page.getByLabel('Which inputs should the result describe?').fill('Synthetic readings')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('They are a random draw from that population').check()
  const misses = page.getByLabel('Highest acceptable miss rate (%)')
  const alarms = page.getByLabel('Highest acceptable false alarm rate (%)')
  await misses.fill('5')
  await alarms.fill('5')
  await expect(page.getByText(/72 failures and 72 passes/)).toBeVisible()
  await expect(page.getByText(/3 inputs cannot meet both limits/)).toBeVisible()
  await misses.fill('0')
  await expect(page.getByText(/No finite sample/)).toBeVisible()
  await misses.fill('100')
  await alarms.fill('100')
  await expect(page.getByText(/The class mix is still unknown/)).toBeVisible()
  await expect(page.getByText('Reserved question')).toHaveCount(0)
  await misses.fill('20')
  await alarms.fill('10')
  await expect(page.getByText(/17 failures and 36 passes/)).toBeVisible()
  await page.getByLabel('The judge may read these JSONL fields').check()
  await page.getByLabel('I will label every input').check()
  await page.getByRole('button', { name: 'Start blind test' }).click()

  await page.getByRole('button', { name: 'Open input 1' }).click()
  await expect(page.getByRole('article', { name: 'Input 1 of 3' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Reference' })).toHaveCount(0)
  await checkLayout(page)
  await label(page, 1)
  await expect(page.getByRole('article', { name: 'Input 2 of 3' })).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Open input 2' }).click()
  await label(page, 2)
  await label(page, 3)

  const report = page.getByRole('region', { name: 'Blind test 1' })
  const rates = report.getByRole('table', { name: 'Error rates on locked test' })
  await expect(rates.getByRole('row', { name: /^Misses/ })).toContainText('0 / 1')
  await expect(rates.getByRole('row', { name: /^False alarms/ })).toContainText('1 / 2')
  await expect(report).toContainText('Even zero errors in this many examples')
  await expect(report).toContainText('1 / 3 · 95% interval')
  await expect(page.getByText('Reserved question')).toHaveCount(0)
  await checkLayout(page)
  const saved = await rates.innerText()
  await page.reload()
  await expect(rates).toBeVisible()
  expect(await rates.innerText()).toBe(saved)
})

test('a refused label shows what is saved and explains what a new test leaves out', async ({
  workspace: { page, openTab },
}) => {
  const reserved = (result: string, i: number) => ({
    input: `Reserved question ${i}`,
    run: `reserved-${i}`,
    result,
  })
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezeJudge(page)
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await uploadEvidence(
    page,
    'reserved.jsonl',
    ['8 metres', '8', '9'].map(reserved),
    'Reserved test',
  )
  await openBlindTests(page)

  const start = page.getByRole('button', { name: 'Start blind test' })
  const population = page.getByLabel('Which inputs should the result describe?')
  await population.fill('   ')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('Highest acceptable miss rate (%)').fill('20')
  await page.getByLabel('Highest acceptable false alarm rate (%)').fill('10')
  await page.getByLabel('The judge may read these JSONL fields').check()
  await page.getByLabel('I will label every input').check()
  await start.click()
  await expect(population).toBeFocused()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await population.fill('Synthetic readings')
  await start.click()

  await page.getByRole('button', { name: 'Open input 1' }).click()
  await page.getByRole('radio', { name: 'Absent' }).check()
  const other = await openTab()
  await uploadEvidence(
    other,
    'later.jsonl',
    [0, 1, 2].map((i) => reserved('later', i)),
    'Reserved test',
  )
  await page.getByRole('button', { name: 'Save final label' }).click()

  await expect(page.getByRole('alert')).toContainText('this blind test has ended')
  await expect(page.getByRole('article')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Blind test 1' })).toContainText(
    'Ended after 0 of 3 labels',
  )
  await expect(page.getByRole('heading', { name: 'No unseen reserved inputs' })).toBeVisible()
  await expect(page.getByText('1 already seen or used')).toBeVisible()
  await expect(
    page.getByText('2 with conflicting evidence or no input ID or full input'),
  ).toBeVisible()
})

test('a refused start asks again about inputs the page had not shown', async ({
  workspace: { page, openTab },
}) => {
  const reserved = (key: number) => ({ input: `Reserved ${key}`, run: `r-${key}`, result: '8' })
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezeJudge(page)
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await uploadEvidence(page, 'first.jsonl', reserved(1), 'Reserved test')
  await openBlindTests(page)

  const population = page.getByLabel('Which inputs should the result describe?')
  await population.fill('Synthetic readings')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('Highest acceptable miss rate (%)').fill('20')
  await page.getByLabel('Highest acceptable false alarm rate (%)').fill('10')
  const promises = [
    page.getByLabel('They are a random draw from that population'),
    page.getByLabel('The judge may read these JSONL fields'),
    page.getByLabel('I will label every input'),
  ]
  for (const promise of promises) await promise.check()
  await uploadEvidence(await openTab(), 'second.jsonl', reserved(2), 'Reserved test')
  await page.getByRole('button', { name: 'Start blind test' }).click()

  await expect(page.getByRole('alert')).toContainText('The reserved inputs changed')
  await expect(page.getByRole('heading', { name: /on 2 reserved inputs/ })).toBeVisible()
  await expect(population).toHaveValue('Synthetic readings')
  for (const promise of promises) await expect(promise).not.toBeChecked()
})

test('a failed status check can be retried without a reload', async ({ workspace: { page } }) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezeJudge(page)
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await uploadEvidence(
    page,
    'reserved.jsonl',
    { input: 'Reserved', run: 'reserved', result: '8' },
    'Reserved test',
  )
  await openBlindTests(page)
  await page.getByLabel('Which inputs should the result describe?').fill('Synthetic readings')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('Highest acceptable miss rate (%)').fill('20')
  await page.getByLabel('Highest acceptable false alarm rate (%)').fill('10')
  await page.getByLabel('The judge may read these JSONL fields').check()
  await page.getByLabel('I will label every input').check()
  await page.getByRole('button', { name: 'Start blind test' }).click()
  const open = page.getByRole('button', { name: 'Open input 1' })
  await expect(open).toBeVisible()

  let checks = 0
  await page.route('**/api/blind-tests', async (route) => {
    checks += 1
    if (checks === 2) return route.abort()
    if (checks > 2) return route.continue()
    const response = await route.fetch({ maxRedirects: 0 })
    const state = await response.json()
    return route.fulfill({
      response,
      json: { ...state, tests: [{ ...state.tests[0], status: 'reading', read: 0 }] },
    })
  })
  await page.reload()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(page.getByText('0 of 1 inputs read by the judge')).toBeVisible()
  await page.getByRole('button', { name: 'Retry loading blind tests' }).click()
  await expect(open).toBeVisible()
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('two frozen judges share labels and reveal separate reports together', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8 metres' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await freezeJudge(page)
  await page.getByLabel('Required text', { exact: true }).fill('8')
  await page.getByLabel('Reason for this revision').fill('Require the reading')
  await page.getByText('Save draft').click()
  await page.getByText('Freeze revision').click()
  await expect(page.getByRole('heading', { name: 'Judge #2 · Frozen' })).toBeVisible()
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await uploadEvidence(
    page,
    'reserved.jsonl',
    ['8 metres', '8', '9'].map((result, i) => ({
      input: `Reserved question ${i}`,
      run: `reserved-${i}`,
      result,
    })),
    'Reserved test',
  )
  await openBlindTests(page)
  await page.getByLabel('Which inputs should the result describe?').fill('Synthetic readings')
  await page.getByLabel('How were these inputs chosen?').fill('Drawn from a synthetic list')
  await page.getByLabel('Highest acceptable miss rate (%)').fill('20')
  await page.getByLabel('Highest acceptable false alarm rate (%)').fill('10')
  const confirm = page.getByLabel('I will label every input')
  await confirm.check()
  await page.getByLabel('Compare with').selectOption('1')
  await expect(confirm).not.toBeChecked()
  await page.getByLabel('Both judges may read these JSONL fields').check()
  await confirm.check()
  await page.getByRole('button', { name: 'Start blind test' }).click()
  await page.getByRole('button', { name: 'Open input 1' }).click()
  const rates = page.getByRole('table', { name: 'Error rates on locked test' })
  const shared = page.getByRole('table', { name: 'Shared cases' })
  for (const position of [1, 2, 3]) {
    await expect(page.getByRole('article', { name: `Input ${position} of 3` })).toBeVisible()
    await expect(rates).toHaveCount(0)
    await expect(shared).toHaveCount(0)
    await label(page, position)
  }
  await expect(shared.getByRole('row', { name: /^Scored/ })).toContainText('3')
  await expect(shared.getByRole('columnheader', { name: 'Inputs' })).toBeVisible()
  await expect(page.getByText(/Neither counts the inputs both judges got right/)).toBeVisible()
  await expect(shared.getByRole('row', { name: /^Misses/ })).toHaveAccessibleName(
    'Misses 0 1 0 0 1',
  )
  await expect(rates).toHaveCount(2)
  await expect(rates.nth(0).getByRole('row', { name: /^Misses/ })).toContainText('1 / 1')
  await expect(rates.nth(1).getByRole('row', { name: /^Misses/ })).toContainText('0 / 1')
  await checkLayout(page)
  await page.setViewportSize({ width: 375, height: 760 })
  await checkLayout(page)
  for (const name of ['Both', 'Neither', 'Inputs']) {
    const heading = shared.getByRole('columnheader', { name })
    const lines = await heading.evaluate((cell) => {
      const range = document.createRange()
      range.selectNodeContents(cell)
      return range.getClientRects().length
    })
    expect(lines, name).toBe(1)
  }
})
