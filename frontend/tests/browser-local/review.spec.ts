import { expect, type Page } from '@playwright/test'
import { test, uploadEvidence } from './evidence-fixtures'

async function createMode(page: Page) {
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
  await expect(page.getByLabel('Target mode').getByRole('option', { name: 'Units' })).toHaveCount(1)
}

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
  await createMode(page)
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

for (const failure of ['malformed', 'invalid fields', 'blocked read', 'full storage']) {
  test('review remains usable with ' + failure, async ({ workspace: { page } }) => {
    await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
    await page.evaluate((problem) => {
      const read = Storage.prototype.getItem
      const write = Storage.prototype.setItem
      Storage.prototype.getItem = function (key) {
        if (key.startsWith('review.')) {
          if (problem === 'blocked read') throw new DOMException('Denied', 'SecurityError')
          if (problem === 'malformed') return '{'
          if (problem === 'invalid fields') return '{"page":"Outcome","filters":null}'
        }
        return read.call(this, key)
      }
      Storage.prototype.setItem = function (key, value) {
        if (key.startsWith('review.') && problem === 'full storage')
          throw new DOMException('Full', 'QuotaExceededError')
        write.call(this, key, value)
      }
    }, failure)
    await page.getByRole('link', { name: 'Review', exact: true }).click()
    await expect(page.getByRole('status').filter({ hasText: 'Queue preferences' })).toBeVisible()
    await expect(page.getByText('Did the user get a usable answer?')).toBeVisible()
    await page.keyboard.press('p')
    await expect(page.getByText('Saved · Pass')).toBeVisible()
    await page.reload()
    await expect(page.getByText('Saved · Pass')).toBeVisible()
  })
}

test('each queue restores its own trace and filter after a server restart', async ({
  workspace: { page, openTab },
  recovery,
}) => {
  const spans = ['ab', 'cd', 'ef'].flatMap((prefix) =>
    Array.from({ length: 24 }, (_, i) => ({
      traceId: prefix.repeat(16),
      spanId: (i + 1).toString(16).padStart(16, '0'),
      name: 'execute_tool reading ' + i,
      startTimeUnixNano: String(i * 2 + 1),
      endTimeUnixNano: String(i * 2 + 2),
    })),
  )
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: 'readings.json',
    mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ resourceSpans: [{ scopeSpans: [{ spans }] }] })),
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill('synthetic-readings')
  await page.getByText('Check file format', { exact: true }).click()
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const heading = page.getByRole('heading', { name: /^Trace #/ })
  const status = page.getByLabel('Review status')
  const next = page.getByRole('button', { name: 'Next trace' })
  await status.selectOption('Untouched')
  await next.click()
  await expect(page.getByText('2 / 3', { exact: true })).toBeVisible()
  const outcome = await heading.innerText()
  const details = page.locator('details[data-span]')
  await expect(details).toHaveCount(24)
  await details.nth(11).locator('summary').click()
  await expect(details.nth(11)).toHaveAttribute('open', '')
  await createMode(page)
  await page.getByRole('button', { name: 'Failure modes' }).click()
  await expect(status).toHaveValue('All')
  await next.click()
  await next.click()
  await expect(page.getByText('3 / 3', { exact: true })).toBeVisible()
  const mode = await heading.innerText()
  expect(mode).not.toEqual(outcome)
  await page.close()
  await recovery.restart()
  const reopened = await openTab()
  await reopened.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(reopened.getByLabel('Active rubric')).toBeVisible()
  await expect(reopened.getByLabel('Review status')).toHaveValue('All')
  await expect(reopened.getByRole('heading', { name: mode })).toBeVisible()
  await reopened.getByRole('button', { name: 'Outcome', exact: true }).click()
  await expect(reopened.getByLabel('Review status')).toHaveValue('Untouched')
  await expect(reopened.getByRole('heading', { name: outcome })).toBeVisible()
})

test('conflicting evidence blocks verdicts until the reviewer resolves it', async ({
  workspace: { page, openTab },
}) => {
  const reading = { input: 'Meter', input_id: 'meter', run: 'one', result: '8' }
  await uploadEvidence(page, 'first.jsonl', reading)
  const review = page.getByRole('link', { name: 'Review', exact: true })
  await review.click()
  const pass = page.getByRole('button', { name: /^Pass\b/ })
  await expect(pass).toBeEnabled()
  const other = await openTab()
  await uploadEvidence(other, 'second.jsonl', { ...reading, result: '9' })
  await pass.click()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.reload()
  await expect(pass).toBeDisabled()
  await expect(page.getByRole('button', { name: /^Fail\b/ })).toBeDisabled()
  await page.keyboard.press('f')
  await page.keyboard.press('p')
  await expect(page.getByLabel('First problem')).toHaveCount(0)
  await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
  await createMode(page)
  await page.getByRole('button', { name: 'Failure modes' }).click()
  await expect(page.getByRole('button', { name: /^Present\b/ })).toBeDisabled()
  await expect(page.getByRole('button', { name: /^Absent\b/ })).toBeDisabled()
  await page.getByRole('link', { name: 'Review evidence', exact: true }).click()
  const form = page.getByRole('form', { name: 'Actual response conflict' })
  await form.getByRole('radio').first().check()
  await form.getByLabel('Reason', { exact: true }).fill('Verified the source reading')
  await form.getByRole('button', { name: 'Save decision' }).click()
  await expect(page.getByText('Verified the source reading', { exact: true })).toBeVisible()
  await review.click()
  await page.getByRole('button', { name: /^Present\b/ }).click()
  await expect(page.getByText('Saved · Present')).toBeVisible()
})

test('freeze a local judge, finish blind review and revisit the original result', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', {
    input: 'Meter reading',
    run: 'one',
    result: '8 {input}',
  })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(page.getByText('Meter reading', { exact: true })).toBeVisible()
  await createMode(page)
  const judges = page.getByRole('button', { name: 'Judges', exact: true })
  let interrupt = true
  let starts = 0
  await page.route('**/api/judges', async (route) => {
    const { kind } = route.request().postDataJSON()
    if (kind === 'run') {
      starts++
      interrupt = true
    }
    if (kind === 'inspect' && interrupt) {
      interrupt = false
      return route.abort()
    }
    return route.continue()
  })
  await judges.click()
  await page.getByRole('button', { name: 'Retry loading judges' }).click()
  await expect(page.getByText('Pass · 8 m')).toBeVisible()
  await page.getByLabel('Required text', { exact: true }).fill('MWh')
  await page.getByRole('textbox', { name: 'Instructions', exact: true }).fill('Inspect {answer}')
  await expect(page.getByText('Preview exact payload')).toBeDisabled()
  await expect(page.getByText(/answer · \/result/)).toBeVisible()
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByText('Preview exact payload').click()
  await expect(page.getByText('Inspect 8 {input}', { exact: true })).toBeVisible()
  await expect(page.locator('pre').first()).toContainText('"answer": "8 {input}"')
  await expect(page.locator('pre').first()).not.toContainText('Inspect')
  await page.getByLabel('Reason for this revision').fill('Require the meter unit')
  await page.getByText('Save draft').click()
  await page.getByText('Freeze revision').click()
  await page.reload()
  await page.getByRole('button', { name: /Run on 1 development/ }).click()
  await page.getByRole('button', { name: 'Retry loading judges' }).click()
  await expect(page.getByText('Run 1 · Judge #1 · complete · 1/1')).toBeVisible()
  expect(starts).toBe(1)
  await expect(page.getByText(/Hidden · 2 blind/)).toBeVisible()
  await expect(page.getByText(/Required text absent/)).toHaveCount(0)
  await page.getByRole('button', { name: 'Outcome', exact: true }).click()
  await page.getByRole('button', { name: /^Pass\b/ }).click()
  await expect(page.getByText('Saved · Pass')).toBeVisible()
  await page.getByRole('button', { name: 'Failure modes' }).click()
  await page.getByRole('button', { name: /^Present\b/ }).click()
  await expect(page.getByText('Saved · Present')).toBeVisible()
  await judges.click()
  await page.getByRole('button', { name: 'Reveal result' }).click()
  await expect(page.getByText(/Required text absent from answer/)).toBeVisible()
  await page.getByLabel('Required text', { exact: true }).fill('Wh')
  await expect(page.locator('del')).toContainText('MWh')
  await page.getByLabel('Reason for this revision').fill('Allow watt hours')
  await page.getByText('Save draft').click()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Judge #2 · Draft' })).toBeVisible()
  await expect(page.getByText(/Required text absent from answer/)).toBeVisible()
  await page.getByRole('link', { name: 'Trace #1' }).click()
  await expect(page.getByText('Meter reading', { exact: true })).toBeVisible()
})

test('changing metres to meters keeps the first run intact after reload', async ({
  workspace: { page },
}) => {
  const rows = [
    { input: 'Pier', result: 'Seven metres', missing: false },
    { input: 'Tower', result: 'Nine', missing: false },
    { input: 'Quay', missing: true },
  ]
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: 'readings.jsonl',
    mimeType: 'application/x-ndjson',
    buffer: Buffer.from(rows.map((row) => JSON.stringify(row)).join('\n') + '\n'),
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill('readings')
  await page.getByText('Check file format', { exact: true }).click()
  await page
    .getByRole('textbox', { name: /^Synthetic JSON template/ })
    .fill(JSON.stringify(rows[0]))
  await page.getByLabel('Input', { exact: true }).fill('/input')
  await page.getByLabel('Actual response', { exact: true }).fill('/result')
  await page.getByLabel('Missing outcome', { exact: true }).fill('/missing')
  await page.getByLabel('Confirm actual response', { exact: true }).check()
  await page.getByRole('button', { name: 'Validate full file' }).click()
  await page.getByRole('button', { name: 'Confirm import' }).click()
  await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  for (const [queue, choice] of [
    ['Outcome', /^Pass\b/],
    ['Failure modes', /^Present\b/],
  ] as const) {
    await page.getByRole('button', { name: queue, exact: true }).click()
    for (let i = 1; i <= 3; i++) {
      await page.getByRole('button', { name: choice }).click()
      await expect(page.getByLabel('Review progress')).toHaveAttribute('value', String(i))
    }
  }
  await page.getByRole('button', { name: 'Judges' }).click()
  let starts = 0
  await page.route('**/api/judges', async (route) => {
    if (route.request().postDataJSON().kind === 'run' && ++starts === 1) {
      const accepted = await route.fetch({ maxRedirects: 0 })
      expect(accepted.ok()).toBe(true)
      return route.abort()
    }
    return route.continue()
  })
  async function check(text: string, reason: string) {
    await page.getByLabel('Required text', { exact: true }).fill(text)
    await page.getByLabel('Reason for this revision').fill(reason)
    await page.getByText('Save draft').click()
    await page.getByText('Freeze revision').click()
    const run = page.getByRole('button', { name: 'Run on 3 development traces' })
    await run.click()
    if (text === 'metres') {
      await expect(page.getByRole('alert')).toContainText('Run status unknown')
      await expect(run).toBeDisabled()
      await page.getByRole('button', { name: 'Retry loading judges' }).click()
      await expect(page.getByText('Run 1 · Judge #1 · complete · 3/3')).toBeVisible()
      expect(starts).toBe(1)
    }
    const reveal = page.getByRole('button', { name: 'Reveal result' })
    for (let remaining = 3; remaining > 0; remaining--) {
      await expect(reveal).toHaveCount(remaining)
      await reveal.first().click()
    }
    await expect(reveal).toHaveCount(0)
  }
  await page.getByLabel('Approve selected JSONL fields').check()
  await check('metres', 'Require the unit')
  const first = page.getByRole('article').filter({ hasText: 'Run 1 · Judge #1' })
  await expect(first).toContainText('1 passed · 1 failed · 1 missing · 0 errors')
  await expect(first).toContainText('Unsuccessful checks · 1')
  const original = await first.innerText()
  await check('meters', 'Test American spelling')
  await page.reload()
  const second = page.getByRole('article').filter({ hasText: 'Run 2 · Judge #2' })
  await expect(second).toContainText('0 passed · 2 failed · 1 missing · 0 errors')
  await expect(second.getByText(/Required text absent from answer/)).toHaveCount(2)
  expect(await first.innerText()).toBe(original)
})

test('a busy project asks for a retry when review opens', async ({ workspace: { page } }) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result: '8' })
  await page.route('**/api/review', (route) =>
    route.fulfill({ status: 503, json: { detail: 'project_busy' } }),
  )
  const review = page.getByRole('link', { name: 'Review', exact: true })
  await review.click()
  await expect(page.getByRole('alert')).toContainText('Another save is still running')
  await page.unroute('**/api/review')
  await page.getByRole('link', { name: 'Back to Items' }).click()
  await review.click()
  await expect(page.getByText('Meter', { exact: true })).toBeVisible()
})

test('a long judge preview scrolls by keyboard', async ({ workspace: { page } }) => {
  const result = Array.from({ length: 200 }, (_, i) => `Reading ${i} in metres.`).join(' ')
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await page.getByLabel('Required text', { exact: true }).fill('metres')
  await page.getByLabel('Approve selected JSONL fields').check()
  await page.getByText('Preview exact payload').click()
  const preview = page.locator('pre').filter({ hasText: 'Reading 199 in metres.' })
  await expect(preview).toHaveAttribute('tabindex', '0')
  await preview.focus()
  await page.keyboard.press('End')
  await expect.poll(() => preview.evaluate((box) => box.scrollTop)).toBeGreaterThan(0)
})
