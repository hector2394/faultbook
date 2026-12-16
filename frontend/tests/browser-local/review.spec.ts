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
