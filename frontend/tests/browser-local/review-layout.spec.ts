import { readFile } from 'node:fs/promises'
import { expect, type Page } from '@playwright/test'
import type { State } from '../../src/review/local/session'
import { createMode, holdNext, itemLinks, test, uploadEvidence } from './evidence-fixtures'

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

for (const [content, result] of [
  ['one word', '3 ' + 'x'.repeat(131072) + ' end-3'],
  ['nonbreaking spaces', 'sample-5 ' + ('x'.repeat(29) + '\u00a0').repeat(4800) + ' end-5'],
] as const) {
  test(
    'a long response shows the last character and selects the exact text with ' + content,
    async ({ workspace: { page }, browserName }) => {
      await uploadEvidence(page, 'readings.jsonl', { input: 'Meter', run: 'meter', result })
      await page.getByRole('link', { name: 'Review', exact: true }).click()
      const response = page.getByRole('region', { name: 'Actual response' }).locator('pre')
      await expect(response).toHaveAttribute('tabindex', '0')
      for (const width of [1360, 320]) {
        await page.setViewportSize({ width, height: 840 })
        const end = await response.evaluate(
          async (box, { expected, browserName }) => {
            await document.fonts.ready
            box.scrollTop = box.scrollHeight
            const range = document.createRange()
            range.selectNodeContents(box)
            const selection = window.getSelection()!
            selection.removeAllRanges()
            selection.addRange(range)
            // Firefox converts nonbreaking spaces to spaces in the plain-text selection.
            const plain = browserName === 'firefox' ? expected.replaceAll('\u00a0', ' ') : expected
            const exact =
              selection.getRangeAt(0).toString() === expected && selection.toString() === plain
            selection.removeAllRanges()
            const last = document.createTreeWalker(box, NodeFilter.SHOW_TEXT).lastChild() as Text
            range.setStart(last, last.length - 1)
            range.setEnd(last, last.length)
            const glyph = range.getBoundingClientRect()
            const bounds = box.getBoundingClientRect()
            return {
              exact,
              visible:
                glyph.width > 0 &&
                glyph.left >= bounds.left &&
                glyph.right <= bounds.right &&
                glyph.top >= bounds.top &&
                glyph.bottom <= bounds.bottom,
            }
          },
          { expected: result, browserName },
        )
        expect(end).toEqual({ exact: true, visible: true })
      }
    },
  )
}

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

test('closing a mode returns to its button and keeps drafts safe from trace links', async ({
  workspace: { page },
  browserName,
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter', run: 'a', result: '8' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await page.getByLabel('First problem').fill('Missing units')
  await page.getByRole('button', { name: 'Save failure' }).click()
  await expect(page.getByText('1 done · 0 deferred · 0 untouched')).toBeVisible()
  await page.setViewportSize({ width: 320, height: 480 })
  await createMode(page)
  await expect(page.getByRole('button', { name: 'New mode' })).toBeFocused()
  const edit = page.getByRole('button', { name: 'Edit', exact: true })
  await edit.click()
  const name = page.getByRole('textbox', { name: 'Name', exact: true })
  await expect(name).toBeFocused()
  await name.fill('Changed name')
  await page.getByRole('link', { name: /Inspect trace/ }).click()
  await expect(name).toHaveValue('Changed name')
  await page.getByRole('button', { name: 'Discard' }).click()
  await expect(edit).toBeFocused()
  await expect(edit).toBeInViewport()
  await expect(page.getByRole('heading', { name: 'Units' })).toBeVisible()
  await page.getByRole('link', { name: /Inspect trace/ }).click()
  await expect(page.getByRole('link', { name: 'Back to items' })).toBeVisible()
  await expect(page.getByRole('main')).toBeFocused()
  await page.keyboard.press(browserName === 'webkit' ? 'Alt+Tab' : 'Tab')
  await expect(page.getByRole('link', { name: 'Back to items' })).toBeFocused()
})

test('a distant checkbox stays in view as long notes settle and Page Down still scrolls', async ({
  workspace: { page },
}) => {
  const inputs = Array.from({ length: 512 }, (_, i) => ({
    input: 'Meter ' + i,
    run: 'meter-' + i,
    result: '8',
  }))
  await uploadEvidence(page, 'readings.jsonl', inputs)
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await page.getByLabel('First problem').fill('Missing units')
  // Reuse a real decision so the test need not submit hundreds of saves.
  await page.route(
    '**/api/review',
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 })
      const state: State = await response.json()
      state.history = state.items.map(({ id, revision }, index) => ({
        ...state.history[0]!,
        id: index + 1,
        execution: id,
        revision,
        note: 'Meter ' + index + '. ' + 'Missing units. '.repeat(60),
      }))
      await route.fulfill({ response, json: state })
    },
    { times: 1 },
  )
  await page.getByRole('button', { name: 'Save failure' }).click()
  await page.getByRole('button', { name: 'Group notes' }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  const notes = page.getByRole('region', { name: 'Failure notes' })
  await expect(notes).toBeVisible()
  const settle = () =>
    page.evaluate(async () => {
      for (let frame = 0; frame < 4; frame++) {
        await new Promise((resolve) => requestAnimationFrame(resolve))
      }
    })
  for (const [label, select] of [
    [/^Meter 256\./, false],
    [/^Meter 64\./, true],
  ] as const) {
    const row = notes.getByLabel(label)
    await row.evaluate(async (box) => {
      await document.fonts.ready
      box.focus()
    })
    if (select) {
      await page.keyboard.press('Space')
      await expect(row).toBeChecked()
    }
    await settle()
    await expect(row).toBeFocused()
    await expect(row).toBeInViewport({ ratio: 1 })
  }
  const top = await notes.evaluate((list) => list.scrollTop)
  await page.keyboard.press('PageDown')
  await expect.poll(() => notes.evaluate((list) => list.scrollTop)).toBeGreaterThan(top)

  const first = notes.getByLabel(/^Meter 0\./)
  await first.check()
  const distant = notes.getByLabel(/^Meter 256\./)
  await distant.evaluate((box) => box.scrollIntoView({ block: 'center' }))
  await settle()
  await expect(first).not.toBeInViewport()
  await distant.check()
  await expect(first).toBeChecked()
  await expect(distant).toBeChecked()
})

async function twoFailures(page: Page) {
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
}

test('tabbing to a partly visible note shows its whole checkbox', async ({
  workspace: { page },
  browserName,
}) => {
  await page.setViewportSize({ width: 1024, height: 640 })
  await twoFailures(page)
  const notes = page.getByRole('region', { name: 'Failure notes' })
  const next = notes.getByLabel('Wrong time')
  await notes.getByRole('link').first().focus()
  await notes.evaluate((list) => {
    const box = list.querySelectorAll('input')[1]!
    list.scrollTop += box.getBoundingClientRect().top - list.getBoundingClientRect().bottom + 6
  })
  await page.keyboard.press(browserName === 'webkit' ? 'Alt+Tab' : 'Tab')
  await expect(next).toBeFocused()
  await expect(next).toBeInViewport({ ratio: 1 })
})

test('a grouping save leaves the next selection intact and updates renamed badges', async ({
  workspace: { page },
}) => {
  await twoFailures(page)
  const first = page.getByLabel('Missing units')
  const next = page.getByLabel('Wrong time')
  const notes = page.getByRole('region', { name: 'Failure notes' })
  await first.check()
  const release = await holdNext(page, '**/api/review')
  const add = page.getByRole('button', { name: 'Add', exact: true })
  await add.click()
  await expect(add).toBeDisabled()
  await next.check()
  release()
  await expect(notes.getByText('Units', { exact: true })).toBeVisible()
  await expect(first).not.toBeChecked()
  await expect(next).toBeChecked()
  await expect(add).toBeEnabled()
  await page.getByRole('button', { name: 'Edit', exact: true }).click()
  await page.getByRole('textbox', { name: 'Name', exact: true }).fill('Energy units')
  await page.getByRole('textbox', { name: 'Reason for change' }).fill('Clarify scope')
  await page.getByRole('button', { name: 'Save mode' }).click()
  await expect(notes.getByText('Energy units', { exact: true })).toBeVisible()
  await expect(notes.getByText('Units', { exact: true })).toBeHidden()
  await expect(next).toBeChecked()
})

test('an edit in another tab stops an export and shows why beside the selection', async ({
  workspace: { page, openTab },
}) => {
  await twoFailures(page)
  const other = await openTab()
  await other.getByRole('link', { name: 'Review', exact: true }).click()
  const first = page.getByLabel('Missing units')
  await first.check()
  await page.setViewportSize({ width: 320, height: 480 })
  await page.addStyleTag({ content: 'html { font-size: 200% } body { font-size: 0.875rem }' })
  const button = page.getByRole('button', { name: 'Export selected (1)' })
  await button.evaluate((element) => element.scrollIntoView({ block: 'end' }))
  const downloads: string[] = []
  page.on('download', (file) => downloads.push(file.suggestedFilename()))
  page.once('dialog', (dialog) => dialog.accept())
  const release = await holdNext(page, '**/api/items/*')
  const reading = page.waitForRequest('**/api/items/*')
  await button.click()
  await reading
  await expect(page.getByRole('button', { name: 'Exporting…' })).toBeDisabled()
  await createMode(other, 'Timing')
  release()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('Evidence changed. Reload before exporting')
  await expect(first).toBeChecked()
  await expect(button).toBeEnabled()
  await expect(alert).toBeInViewport({ ratio: 1 })
  await expect(alert).toBeFocused()

  const retry = await holdNext(page, '**/api/review')
  page.once('dialog', (dialog) => dialog.accept())
  await button.click()
  await expect(page.getByRole('button', { name: 'Exporting…' })).toBeDisabled()
  const search = page.getByLabel('Search notes')
  await search.fill('units')
  retry()
  await expect(alert).toContainText('Review changed. Reload before exporting')
  await expect(search).toBeFocused()
  expect(downloads).toEqual([])
})

async function exportedNotes(page: Page, count: number) {
  const download = page.waitForEvent('download')
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByText(`Export selected (${count})`).click()
  const file = await download
  expect(file.suggestedFilename()).toBe('review-examples.jsonl')
  const lines = (await readFile(await file.path(), 'utf8')).trimEnd().split('\n')
  expect(lines).toHaveLength(count)
  return lines.map((line) => JSON.parse(line))
}

test('filtering notes keeps the selection and groups only the visible notes', async ({
  workspace: { page },
}) => {
  await twoFailures(page)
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
  await expect(time).toBeChecked()
  await expect(first).not.toBeChecked()
  await first.check()
  await search.fill('units')
  const [record] = await exportedNotes(page, 1)
  expect(record.selection).toBe('hand-picked')
  expect(record.trace).not.toHaveProperty('review')
  expect(record.history).toMatchObject([
    { note: expect.stringMatching(/^Missing units/), execution: record.trace.id },
  ])
  expect(record.rubrics).toMatchObject([{ name: 'Units' }])
  expect(record.groups).toEqual([record.rubrics[0].id])
  await search.clear()
  expect(await exportedNotes(page, 2)).toEqual([
    record,
    expect.objectContaining({
      groups: [],
      rubrics: [],
      history: [expect.objectContaining({ note: 'Wrong time' })],
    }),
  ])
  await search.fill('units')
  await page.route('**/api/review', (route) =>
    route.fulfill({ status: 503, json: { detail: 'project_busy' } }),
  )
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByText('Export selected (1)').click()
  await expect(page.getByRole('alert')).toContainText('Another save is still running')
  await expect(first).toBeChecked()
  await page.unroute('**/api/review')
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
