import { expect, type Route } from '@playwright/test'
import { createMode, test, uploadEvidence } from './evidence-fixtures'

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
  const history = page.locator('details').filter({ hasText: 'Review history (1)' })
  await history.locator('summary').click()
  await expect(history.getByText('Present', { exact: true })).toBeVisible()
  await expect(history).not.toContainText('Missing units')
  await page.getByRole('button', { name: 'Outcome', exact: true }).click()
  await expect(page.getByText('Missing units').first()).toBeVisible()
  await page.keyboard.press('u')
  await expect(page.getByText('0 done · 0 deferred · 1 untouched')).toBeVisible()
  await history.locator('summary').click()
  await expect(history.getByText('Fail · Undone')).toBeVisible()
  await expect(history).toContainText('Missing units')
  await expect(history).not.toContainText('Present')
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
  const last = details.last().locator('summary')
  await last.focus()
  await page.keyboard.press('e')
  await expect(page.locator('details[data-span][open]')).toHaveCount(24)
  await expect(last).toBeFocused()
  await expect(last).toBeInViewport()
  await page.keyboard.press('e')
  await expect(page.locator('details[data-span][open]')).toHaveCount(0)
  await expect(last).toBeInViewport()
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
  workspace: { page, openTab },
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
  await expect(page.getByRole('alert')).toContainText('Could not load judges')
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
  await expect(page.getByRole('alert')).toContainText('Could not check the run')
  await page.getByRole('button', { name: 'Retry loading judges' }).click()
  await expect(page.getByText('Run 1 · Judge #1 · complete · 1/1')).toBeVisible()
  expect(starts).toBe(1)
  await expect(page.getByText(/Hidden · 2 blind decisions left/)).toBeVisible()
  await expect(page.getByText(/Required text absent/)).toHaveCount(0)
  const peer = await openTab()
  await peer.getByRole('link', { name: 'Review', exact: true }).click()
  await peer.getByRole('button', { name: 'Judges', exact: true }).click()
  await expect(peer.getByText(/Hidden · 2 blind decisions left/)).toBeVisible()
  await page.getByRole('button', { name: 'Outcome', exact: true }).click()
  await page.getByRole('button', { name: /^Pass\b/ }).click()
  await expect(page.getByText('Saved · Pass')).toBeVisible()
  const refresh = peer.getByText('Preview exact payload')
  await refresh.click()
  await expect(peer.getByText(/Hidden · 1 blind decision left/)).toBeVisible()
  await expect(peer.getByText(/Required text absent/)).toHaveCount(0)
  await page.getByRole('button', { name: 'Failure modes' }).click()
  await page.getByRole('button', { name: /^Present\b/ }).click()
  await expect(page.getByText('Saved · Present')).toBeVisible()
  await judges.click()
  const reveal = page.getByRole('button', { name: 'Reveal result' })
  await expect(reveal).toBeEnabled()
  await page.getByLabel('Reason for this revision').fill('Revisit this rule')
  await expect(reveal).toBeDisabled()
  const trace = page.getByRole('link', { name: 'Trace #1' })
  const entries = await page.evaluate(() => history.length)
  await trace.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Reason for this revision')).toHaveValue('Revisit this rule')
  expect(await page.evaluate(() => history.length)).toBe(entries)
  await page.getByRole('button', { name: 'Discard', exact: true }).click()
  await reveal.click()
  await expect(page.getByText(/Required text absent from answer/)).toBeVisible()
  await refresh.click()
  await expect(peer.getByText(/Required text absent from answer/)).toBeVisible()
  await peer.close()
  await page.getByLabel('Required text', { exact: true }).fill('Wh')
  await expect(page.locator('del')).toContainText('MWh')
  await page.getByLabel('Reason for this revision').fill('Allow watt hours')
  await page.getByText('Save draft').click()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Judge #2 · Draft' })).toBeVisible()
  await expect(page.getByText(/Required text absent from answer/)).toBeVisible()
  await trace.click()
  await expect(page.getByText('Meter reading', { exact: true })).toBeVisible()
  await expect(page.getByRole('main')).toBeFocused()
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
    if (route.request().postDataJSON().kind === 'run') {
      starts++
      const accepted = await route.fetch({ maxRedirects: 0 })
      expect(accepted.ok()).toBe(true)
      return starts === 1 ? route.abort() : route.fulfill({ status: 502 })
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
    const revision = text === 'metres' ? 1 : 2
    await expect(page.getByRole('alert')).toContainText('Run status unknown')
    await expect(run).toBeDisabled()
    await page.getByRole('button', { name: 'Retry loading judges' }).click()
    await expect(
      page.getByText(`Run ${revision} · Judge #${revision} · complete · 3/3`),
    ).toBeVisible()
    expect(starts).toBe(revision)
    const reveal = page.getByRole('button', { name: 'Reveal result' })
    const traces = page.getByRole('article').first().getByRole('link')
    await expect(traces).toHaveCount(3)
    expect((await traces.allTextContents()).sort()).toEqual(['Trace #1', 'Trace #2', 'Trace #3'])
    for (let remaining = 3; remaining > 0; remaining--) {
      await expect(reveal).toHaveCount(remaining)
      await reveal.first().click()
      const result = page.locator('article p:focus')
      await expect(result).toContainText(/Pass|Fail|Missing evidence/)
      await expect(result).toBeInViewport()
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
  const trace = first.getByRole('link').last()
  await trace.focus()
  await expect(trace).toBeInViewport()
  await page.setViewportSize({ width: 320, height: 568 })
  await expect(trace).toBeFocused()
  await expect(trace).toBeInViewport()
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

test('a narrow judge preview comes before history and scrolls by keyboard', async ({
  workspace: { page },
}) => {
  const result = Array.from({ length: 200 }, (_, i) => `Reading ${i} in metres.`).join(' ')
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'one', result })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.getByRole('button', { name: 'Judges', exact: true }).click()
  await page.setViewportSize({ width: 360, height: 640 })
  await page.getByLabel('Required text', { exact: true }).fill('metres')
  await page.getByLabel('Approve selected JSONL fields').check()
  const show = page.getByText('Preview exact payload')
  await page.setViewportSize({ width: 320, height: 480 })
  const pending = page.getByRole('status').filter({ hasText: 'Preparing preview' })
  let previewRequest: Route | undefined
  await page.route('**/api/judges', (route) => {
    previewRequest = route
  })
  await show.click()
  await expect(show).toBeDisabled()
  await expect(pending).toBeInViewport({ ratio: 1 })
  await expect.poll(() => !!previewRequest).toBe(true)
  await previewRequest!.fulfill({ status: 503, json: { detail: 'project_busy' } })
  await expect(page.getByRole('alert')).toContainText('Another save is still running')
  await expect(pending).toHaveCount(0)
  await expect(page.getByRole('alert')).toBeInViewport({ ratio: 1 })
  await page.unroute('**/api/judges')
  await show.evaluate((button) => button.scrollIntoView({ block: 'end' }))
  await show.click()
  const preview = page.locator('pre').filter({ hasText: 'Reading 199 in metres.' })
  await expect(preview).toHaveAttribute('tabindex', '0')
  await expect(page.getByRole('region', { name: 'Preview result' })).toBeFocused()
  await expect(page.getByText('Rendered instructions · for review only')).toBeInViewport({
    ratio: 1,
  })
  await page.setViewportSize({ width: 360, height: 640 })
  const history = page.getByRole('heading', { name: 'Revision history' })
  expect((await preview.boundingBox())!.y).toBeLessThan((await history.boundingBox())!.y)
  await preview.focus()
  await page.keyboard.press('End')
  await expect.poll(() => preview.evaluate((box) => box.scrollTop)).toBeGreaterThan(0)
})
