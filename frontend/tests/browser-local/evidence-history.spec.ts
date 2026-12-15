import { expect, type Locator, type Page } from '@playwright/test'
import { itemLinks, linkTo, openReview, test, uploadEvidence } from './evidence-fixtures'

const conflicts = {
  run: 'sensor-run',
  input_id: 'sensor-input',
  input: 'Synthetic question about the sensor.',
}
const firstAnswer = 'The first meter recorded 18 MWh.'
const secondAnswer = 'The second meter recorded 20 MWh.'
const thirdAnswer = 'The manual ledger recorded 21 MWh.'
const accepted = 'The first meter was synchronized with the original sample.'
const refused = 'The second meter should replace the original choice.'
const pending = 'Some execution evidence still needs review.'

function alternative(form: Locator, text: string) {
  return form.getByRole('listitem').filter({ hasText: text })
}

function conflictForm(page: Page) {
  return page.getByRole('form', { name: 'Actual response conflict', exact: true })
}

function decisions(page: Page) {
  return page.getByRole('region', { name: 'Review decisions', exact: true })
}

async function expectVersion(page: Page, link: string, filename: string, answer: string) {
  await page.goto('/' + link)
  await expect(page.getByRole('heading', { name: 'Evidence version', exact: true })).toBeVisible()
  await expect(page.getByText('synthetic-meter', { exact: true })).toBeVisible()
  await expect(page.getByText(filename, { exact: true })).toBeVisible()
  await expect(page.getByRole('main')).toContainText(answer)
  expect(new URL(page.url()).hash).toBe(link)
}

test('keeps exact evidence versions and refuses a decision from a stale review', async ({
  workspace,
}) => {
  const { page, openTab } = workspace
  await uploadEvidence(page, 'first-meter.jsonl', { ...conflicts, result: firstAnswer })
  const [detail] = await itemLinks(page, 1)
  if (!detail) throw new Error('Missing execution')
  await page.goto('/' + detail)
  const original = await linkTo(page.getByRole('link', { name: 'Open version 1', exact: true }))
  await expectVersion(page, original, 'first-meter.jsonl', firstAnswer)
  const identifiers = page.getByRole('region', { name: 'Recorded identifiers', exact: true })
  await expect(identifiers.getByText(conflicts.input_id, { exact: true })).toBeVisible()
  await expect(identifiers.getByText(conflicts.run, { exact: true })).toBeVisible()
  const provenance = page.getByRole('region', { name: 'Source provenance', exact: true })
  const method = provenance.getByText('Sampling method', { exact: true }).locator('..')
  await expect(method.getByText('Unknown', { exact: true })).toBeVisible()

  await uploadEvidence(page, 'second-meter.jsonl', { ...conflicts, result: secondAnswer })
  expect(await itemLinks(page, 1)).toEqual([detail])
  let reviewRequested = false
  page.on('request', (request) => {
    if (request.method() === 'GET' && /\/api\/items\/[^/]+\/review$/.test(request.url()))
      reviewRequested = true
  })
  await page.goto('/' + detail)
  await expect(
    page.getByText('Evidence conflicts. This view does not select a version.', { exact: true }),
  ).toBeVisible()
  const second = await linkTo(page.getByRole('link', { name: 'Open version 2', exact: true }))
  expect(reviewRequested).toBe(false)
  await expectVersion(page, second, 'second-meter.jsonl', secondAnswer)
  await expect(page.getByRole('main')).not.toContainText(firstAnswer)

  await page.goto('/' + detail)
  await openReview(page)
  const form = conflictForm(page)
  await expect(form.getByRole('radio')).toHaveCount(2)
  await expect(form.getByRole('radio', { checked: true })).toHaveCount(0)
  expect(
    await linkTo(alternative(form, firstAnswer).getByRole('link', { name: 'Open source version' })),
  ).toBe(original)
  expect(
    await linkTo(
      alternative(form, secondAnswer).getByRole('link', { name: 'Open source version' }),
    ),
  ).toBe(second)
  await alternative(form, firstAnswer).getByRole('radio').check()
  const save = form.getByRole('button', { name: 'Save decision', exact: true })
  expect(await form.evaluate((element) => (element as HTMLFormElement).checkValidity())).toBe(false)
  await form.getByLabel('Reason', { exact: true }).fill(accepted)
  expect(await form.evaluate((element) => (element as HTMLFormElement).checkValidity())).toBe(true)

  const stale = await openTab()
  await stale.goto('/' + detail)
  await openReview(stale)
  const staleForm = conflictForm(stale)
  await alternative(staleForm, secondAnswer).getByRole('radio').check()
  await staleForm.getByLabel('Reason', { exact: true }).fill(refused)
  await save.click()
  await expect(page.getByText(accepted, { exact: true })).toBeVisible()
  await expect(decisions(page).getByText(/^Current decision\b/)).toBeVisible()
  const rejection = stale.waitForResponse(
    (response) =>
      response.request().method() === 'POST' && /\/api\/items\/[^/]+\/review$/.test(response.url()),
  )
  await staleForm.getByRole('button', { name: 'Save decision', exact: true }).click()
  expect((await rejection).status()).toBe(409)
  await expect(stale.getByRole('alert')).toHaveText(
    'This review is out of date. Reload the evidence before making a decision.',
  )
  await expect(staleForm).toHaveCount(0)
  await stale.getByRole('button', { name: 'Reload evidence', exact: true }).click()
  await expect(stale.getByText(accepted, { exact: true })).toBeVisible()
  await expect(stale.getByText(refused, { exact: true })).toHaveCount(0)
  await page.getByRole('link', { name: 'Back to execution', exact: true }).click()
  await expect(page.getByRole('region', { name: 'Actual response', exact: true })).toContainText(
    firstAnswer,
  )

  await uploadEvidence(page, 'manual-ledger.jsonl', { ...conflicts, result: thirdAnswer })
  expect(await itemLinks(page, 1)).toEqual([detail])
  await page.goto('/' + detail)
  await openReview(page)
  await expect(page.getByText(accepted, { exact: true })).toBeVisible()
  await expect(decisions(page).getByText(/^Superseded decision\b/)).toBeVisible()
  await expect(alternative(conflictForm(page), thirdAnswer)).toBeVisible()
  await expectVersion(page, original, 'first-meter.jsonl', firstAnswer)
  await page.reload()
  await expect(page.getByText('first-meter.jsonl', { exact: true })).toBeVisible()
  await expect(page.getByRole('main')).not.toContainText(thirdAnswer)
  const unavailable = detail + '/versions/never-recorded'
  await page.goto('/' + unavailable)
  await expect(
    page.getByRole('heading', { name: 'Example unavailable', exact: true }),
  ).toBeVisible()
  await expect(page.getByRole('main')).not.toContainText(firstAnswer)
  expect(new URL(page.url()).hash).toBe(unavailable)
})

test('records an explicit replay for a possible no-ID match without removing either record', async ({
  workspace: { page },
}) => {
  const input = 'Synthetic no-ID question.'
  const result = 'Synthetic approximate reading.'
  await uploadEvidence(page, 'anonymous-first.jsonl', { input, result })
  const [detail] = await itemLinks(page, 1)
  if (!detail) throw new Error('Missing first anonymous execution')
  await uploadEvidence(page, 'anonymous-second.jsonl', { result, input })
  const before = await itemLinks(page, 2)
  expect(before).toContain(detail)
  await page.goto('/' + detail)
  await expect(page.getByText(pending, { exact: true })).toBeVisible()
  await openReview(page)
  const form = page.getByRole('form', { name: 'Possible execution match', exact: true })
  await expect(form.getByRole('radio', { checked: true })).toHaveCount(0)
  await expect(form.getByRole('radio', { name: 'Separate executions', exact: true })).toBeEnabled()
  await form.getByRole('radio', { name: 'Same execution (replay)', exact: true }).check()
  const reason = 'The second file is a new export of the same anonymous run.'
  await form.getByLabel('Reason', { exact: true }).fill(reason)
  await form.getByRole('button', { name: 'Save decision', exact: true }).click()
  await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await expect(decisions(page).getByText(/^Current decision\b/)).toBeVisible()
  expect(await itemLinks(page, 2)).toEqual(before)
})

test('keeps both observed run inputs and hides prior history once the group is reserved', async ({
  workspace: { page },
}) => {
  const input_id = 'meter-question'
  const first = {
    input_id,
    run: 'east-run',
    input: 'Read the east meter.',
    result: 'East reading.',
  }
  const second = {
    input_id,
    run: 'west-run',
    input: 'Read the west meter.',
    result: 'West reading.',
  }
  await uploadEvidence(page, 'east.jsonl', first)
  const [east] = await itemLinks(page, 1)
  if (!east) throw new Error('Missing first execution')
  await uploadEvidence(page, 'west.jsonl', second)
  const before = await itemLinks(page, 2)
  const west = before.find((link) => link !== east)
  if (!west) throw new Error('Missing second execution')

  await page.goto('/' + east)
  const oldVersion = await linkTo(page.getByRole('link', { name: 'Open version 1', exact: true }))
  await openReview(page)
  const form = page.getByRole('form', { name: 'Changed input under a stable ID', exact: true })
  await expect(form.getByRole('radio')).toHaveCount(2)
  await expect(alternative(form, second.input)).toBeVisible()
  await alternative(form, first.input).getByRole('radio').check()
  const reason = 'The question identifier originally referred to the east meter.'
  await form.getByLabel('Reason', { exact: true }).fill(reason)
  await form.getByRole('button', { name: 'Save decision', exact: true }).click()
  await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText(reason, { exact: true })).toBeVisible()

  for (const [link, observed] of [
    [east, first.input],
    [west, second.input],
  ] as const) {
    await page.goto('/' + link)
    await expect(page.getByRole('region', { name: 'Input', exact: true })).toContainText(observed)
  }
  await uploadEvidence(page, 'reserved.jsonl', { ...second, run: 'reserved-run' }, 'Reserved audit')
  await expect(page.getByText('Restricted executions', { exact: true })).toBeVisible()
  expect(await itemLinks(page, 0)).toEqual([])
  for (const link of [east, oldVersion]) {
    await page.goto('/' + link)
    await expect(
      page.getByRole('heading', { name: 'Example unavailable', exact: true }),
    ).toBeVisible()
    await expect(page.getByRole('main')).not.toContainText(first.input)
    await expect(page.getByRole('main')).not.toContainText(second.input)
    expect(new URL(page.url()).hash).toBe(link)
  }
})

test('reviews ordered steps and remembers only the selected metadata paths', async ({
  workspace,
}) => {
  const { page } = workspace
  const row = {
    ...conflicts,
    result: firstAnswer,
    steps: ['Read', 'Calculate'],
    region: 'private sample',
  }
  const template = { input: 'prompt', result: 'reply', steps: ['example'], region: 'example' }

  async function stage() {
    await page.getByRole('textbox', { name: /^Source/ }).fill('steps')
    await page.getByLabel('Execution file', { exact: true }).setInputFiles({
      name: 'steps.jsonl',
      mimeType: 'application/x-ndjson',
      buffer: Buffer.from(JSON.stringify(row) + '\n'),
    })
    await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  }

  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await stage()
  await page
    .getByRole('textbox', { name: /^Synthetic JSON template/ })
    .fill(JSON.stringify(template))
  await page.getByLabel('Input', { exact: true }).fill('/input')
  await page.getByLabel('Actual response', { exact: true }).fill('/result')
  await page.getByLabel('Ordered evidence', { exact: true }).fill('/steps')
  const confirm = page.getByLabel('Confirm actual response', { exact: true })
  await confirm.check()
  await page.getByText('Private metadata (optional)').click()
  await page.getByLabel('/region', { exact: true }).check()
  await expect(confirm).not.toBeChecked()
  await confirm.check()
  await page.getByRole('button', { name: 'Validate full file' }).click()
  await page.getByRole('button', { name: 'Confirm import' }).click()
  await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
  const [detail] = await itemLinks(page, 1)
  await page.goto('/' + detail)
  const steps = page.getByRole('region', { name: 'Ordered evidence' })
  await expect(steps.locator('pre')).toHaveText(row.steps)
  await expect(page.getByRole('main')).not.toContainText(row.region)
  await page.getByRole('link', { name: 'Open version 1' }).click()
  await expect(page.getByRole('region', { name: 'Observed evidence' })).toContainText('Calculate')
  await expect(page.getByRole('main')).not.toContainText(row.region)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.getByRole('button', { name: 'Import another file', exact: true }).click()
  await stage()
  await page.getByRole('button', { name: 'Use saved mapping' }).click()
  await expect(page.getByText('/region', { exact: true })).toBeVisible()
  await expect(page.getByRole('main')).not.toContainText(row.region)
})
