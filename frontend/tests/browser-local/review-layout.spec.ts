import { expect } from '@playwright/test'
import { createMode, itemLinks, test, uploadEvidence } from './evidence-fixtures'

test('long responses scroll by keyboard without pushing the rest of the evidence off the page', async ({
  workspace: { page },
}) => {
  const result = Array.from({ length: 180 }, (_, i) => 'Reading ' + i).join('\n')
  await uploadEvidence(page, 'readings.jsonl', { input: 'Meter', run: 'meter', result })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const response = page.getByRole('region', { name: 'Actual response' }).locator('pre')
  await expect(response).toHaveAttribute('tabindex', '0')
  await expect(response).toContainText('Reading 179')
  await response.focus()
  await page.keyboard.press('End')
  await expect.poll(() => response.evaluate((box) => box.scrollTop)).toBeGreaterThan(0)
  await expect(page.getByRole('region', { name: 'Input' }).locator('pre')).not.toHaveAttribute(
    'tabindex',
  )
})

test('a long producer ID can be read by keyboard without hiding the input', async ({
  workspace: { page },
}) => {
  const run = 'reading_'.repeat(2100) + 'last'
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run, result: '8 MWh' })
  await page.setViewportSize({ width: 360, height: 640 })
  const [href] = await itemLinks(page, 1)
  const link = page.getByRole('list', { name: 'Executions' }).getByRole('link')
  await expect(link).toContainText('Trace #' + href?.split('/').pop())
  await link.click()
  await expect(page.getByText(run, { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(page.getByText('Meter', { exact: true })).toBeInViewport()
  const id = page.locator('dd').filter({ hasText: 'reading_' })
  await expect(id).toContainText(run)
  await expect(id.getByText('string', { exact: true })).toBeInViewport()
  const scroller = id.locator('[tabindex="0"]')
  await scroller.focus()
  await page.keyboard.press('End')
  await expect.poll(() => scroller.evaluate((box) => box.scrollTop)).toBeGreaterThan(0)
})

test('a small phone shows the rubric, trace controls and the first line of input together', async ({
  workspace: { page },
}) => {
  const run = '0123456789abcdef'.repeat(2)
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run, result: '8 MWh' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await createMode(page)
  await page.setViewportSize({ width: 320, height: 568 })
  await page.getByRole('button', { name: 'Failure modes' }).click()
  await expect(page.getByLabel('Active rubric')).toBeInViewport()
  await expect(page.getByLabel('Review status')).toBeInViewport()
  await expect(page.getByRole('heading', { name: /^Trace #/ })).toBeInViewport()
  const producer = page.getByText(run, { exact: true })
  await expect(producer).toBeInViewport()
  const lines = await producer.evaluate((id) => {
    const text = document.createRange()
    text.selectNodeContents(id)
    return text.getClientRects().length
  })
  expect(lines).toBe(1)
  await expect(page.getByText('Meter', { exact: true })).toBeInViewport({ ratio: 1 })
})

test('phone reviewers can reach a decision and return to the same evidence', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'meter', result: '8 MWh' })
  await page.setViewportSize({ width: 360, height: 640 })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const decision = page.getByRole('complementary', { name: 'Review decision' })
  await expect(decision).toBeVisible()
  const jump = page.getByRole('button', { name: 'Jump to decision' })
  await expect(jump).toBeInViewport()
  await jump.click()
  await expect(decision).toBeFocused()
  await expect(decision.getByRole('button', { name: /^Pass/ })).toBeInViewport()
  await page.getByRole('button', { name: 'Back to evidence' }).click()
  await expect(page.getByRole('region', { name: 'Execution details' })).toBeFocused()
  await expect(page.getByRole('region', { name: 'Input' }).getByText('Meter')).toBeInViewport()
  await jump.click()
  await decision.getByRole('button', { name: /^Pass/ }).click()
  await expect(page.getByText('Saved · Pass')).toBeInViewport()
  await expect(decision).toBeFocused()
})

test('filtering notes keeps the selection and groups only the visible notes', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'readings.jsonl', [
    { input: 'Meter A', run: 'a', result: '8' },
    { input: 'Meter B', run: 'b', result: '4' },
  ])
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  for (const note of ['Missing units. ' + 'Reading 8. '.repeat(80), 'Wrong time']) {
    await page.getByRole('button', { name: /^Fail\b/ }).click()
    await page.getByLabel('First problem').fill(note)
    await page.getByRole('button', { name: 'Save failure' }).click()
  }
  await expect(page.getByText('2 done · 0 deferred · 0 untouched')).toBeVisible()
  await createMode(page)
  await page.getByLabel('Target mode').selectOption({ label: 'Units' })
  const search = page.getByLabel('Search notes')
  const time = page.getByRole('checkbox', { name: 'Wrong time' })
  const first = page.getByLabel('Missing units')
  await time.check()
  await expect(time).toBeInViewport()
  await search.fill('i')
  await expect(first).toBeInViewport()
  await search.fill('units')
  await expect(time).toBeHidden()
  await expect(page.getByText('Export selected (0)')).toBeDisabled()
  await search.clear()
  await expect(time).toBeChecked()
  await first.check()
  await search.fill('UNITS')
  await expect(page.getByText('Export selected (1)')).toBeEnabled()
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText(/Revision 1 · 1 note/)).toBeVisible()
  await search.clear()
  await page.getByLabel('Filter notes').selectOption({ label: 'Ungrouped' })
  await expect(time).toBeVisible()
  await expect(page.getByRole('checkbox')).toHaveCount(1)
})

test('long failure mode names wrap beside notes and the editor receives focus', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'meter', result: '8' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await page.getByLabel('First problem').fill('Missing units')
  await page.getByRole('button', { name: 'Save failure' }).click()
  await expect(page.getByText('Saved · Fail')).toBeVisible()
  await page.setViewportSize({ width: 320, height: 640 })
  const name = 'unit_mismatch_'.repeat(16)
  await createMode(page, name)
  await page.getByLabel('Target mode').selectOption({ label: name })
  await page.getByLabel('Missing units').check()
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await expect(page.getByText(/Revision 1 · 1 note/)).toBeVisible()
  const panel = page.getByRole('main')
  for (const width of [320, 1024]) {
    await page.setViewportSize({ width, height: 640 })
    expect(await panel.evaluate((node) => node.scrollWidth - node.clientWidth)).toBe(0)
  }
  const note = page.getByLabel('Missing units')
  await note.focus()
  await page.setViewportSize({ width: 1024, height: 480 })
  await expect(note).toBeInViewport({ ratio: 1 })
  await page.setViewportSize({ width: 1024, height: 360 })
  await expect(note).toBeInViewport({ ratio: 1 })
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  const field = page.getByRole('textbox', { name: 'Name', exact: true })
  await expect(field).toBeFocused()
  await expect(field).toHaveValue(name)
})

test('empty Review has a page heading and a route to import', async ({ workspace: { page } }) => {
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(page.getByRole('heading', { level: 1, name: /No development traces/ })).toBeVisible()
  await page
    .getByRole('main')
    .getByRole('link', { name: /Import/ })
    .click()
  await expect(page.getByLabel('Execution file', { exact: true })).toBeVisible()
})
