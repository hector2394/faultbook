import type { Page } from '@playwright/test'
import { checkLayout, expect, test } from './checks'
import { chooseExample, openPicker, validateFile, confirmImport, viewItems } from './importFlow'

async function direct(page: Page, file = 'spans.jsonl') {
  await chooseExample(page, file)
  await expect(page.getByText('OTLP structure recognized')).toBeVisible()
  await expect(page.getByText('Map fields')).toHaveCount(0)
  await validateFile(page)
  await confirmImport(page)
  if (file === 'logs.jsonl') {
    for (const category of ['new', 'unchanged', 'enriched', 'conflicting']) {
      await expect(page.locator('dl div').filter({ hasText: category }).locator('dd')).toHaveText(
        '1',
      )
    }
  }
  await viewItems(page)
}

test('spans and logs work offline and leave Practice and study totals untouched', async ({
  page,
  context,
}) => {
  await page.goto('/')
  const table = page.getByRole('table', { name: /Error rates/ })
  const before = await table.innerText()
  await page.getByText('Review trace').click()
  await page.getByText('Practice', { exact: true }).click()
  await expect(page.getByText('Unlabeled')).toBeVisible()
  await page.keyboard.press('p')
  await expect(page.getByText(/1 of 4 reviewed/)).toBeVisible()
  await page.evaluate(() => document.fonts.ready)
  const requests: string[] = []
  page.on('request', (request) => requests.push(request.url()))
  await context.setOffline(true)
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  await direct(page)
  await direct(page, 'logs.jsonl')
  await expect(page.getByText('7 of 7 executions')).toBeVisible()
  await page.getByRole('combobox', { name: 'Filter by batch' }).selectOption('logs')
  await expect(page.getByText('4 of 7 executions')).toBeVisible()
  await page.getByRole('combobox', { name: 'Filter by signal' }).selectOption('Conflict')
  await expect(page.getByText('1 of 7 executions')).toBeVisible()
  await page.getByText('grid/run-003').click()
  await expect(page.getByText(/Conflicting answers/)).toBeVisible()
  await expect(page.getByText(/logs · Ridge 3 produced 17 MWh/)).toBeVisible()
  await page.getByText('Back to items').click()
  await page.getByText('Clear filters').click()
  await page.getByText('grid/run-002').click()
  await expect(page.getByText('$0.0032 reported')).toBeVisible()
  await page.getByRole('link', { name: 'Judges', exact: true }).click()
  await expect(table).toBeVisible()
  expect(await table.innerText()).toBe(before)
  await page.getByText('Review trace').click()
  await page.getByText('Practice', { exact: true }).click()
  await expect(page.getByText(/1 of 4 reviewed/)).toBeVisible()
  await page.keyboard.press('u')
  await expect(page.getByText('Unlabeled')).toBeVisible()
  expect(requests).toEqual([])
})

test('filters, keyboard focus, reruns, history and links preserve the exact evidence', async ({
  page,
}) => {
  await page.goto('/#/items')
  await direct(page)
  const search = page.getByRole('searchbox')
  await search.focus()
  await page.keyboard.type('jekf?123')
  await expect(page.getByText('No matching executions')).toBeVisible()
  await expect(search).toHaveValue('jekf?123')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByText('Clear filters').click()
  await page.getByRole('combobox', { name: 'Filter by mode' }).selectOption('Unsupported answer')
  await search.fill('meter-Delta')
  await expect(page.getByText('2 of 6 executions')).toBeVisible()
  await search.blur()
  await page.keyboard.press('j')
  const first = page.getByRole('link', { name: /grid\/run-001/ })
  await expect(first).toBeFocused()
  expect(await first.evaluate((el) => getComputedStyle(el).outlineStyle)).not.toBe('none')
  await page.keyboard.press('ArrowDown')
  const second = page.getByRole('link', { name: /grid\/run-002/ })
  await expect(second).toBeFocused()
  await page.keyboard.press('k')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'grid/run-001' })).toBeVisible()
  await expect(page.getByText('Delta produced 38 MWh.')).toBeVisible()
  await expect(page.getByText('1 / 2')).toBeVisible()
  await expect(page.getByText('Structural wrapper only')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Tool calls 2' })).toBeVisible()
  const tree = page.getByRole('region', { name: 'Span tree' })
  const call1 = page.getByRole('button', { name: /01 read_meter/ })
  await tree.getByRole('link', { name: /01 read_meter/ }).click()
  await expect(call1).toBeFocused()
  await expect(page.getByRole('group', { name: 'Tool result' })).toContainText(
    '<b>site unavailable</b>',
  )
  await expect(page.locator('pre b')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Copy tool result' })).toBeVisible()
  await page.getByText('Locate span 1').click()
  await expect(tree.getByRole('link', { name: /01 read_meter/ })).toBeFocused()
  await tree.getByRole('link', { name: /02 read_meter/ }).click()
  await expect(page.getByText('[]', { exact: true })).toBeVisible()
  const evidenceUrl = page.url()
  expect(evidenceUrl).toContain('#/items/grid%2Frun-001/steps/span-read-2')
  await page.keyboard.press('j')
  await expect(page.getByRole('heading', { name: 'grid/run-002' })).toBeVisible()
  await expect(page.getByText('Delta produced 38 MWh.')).toBeVisible()
  await expect(call1).toHaveAttribute('aria-expanded', 'false')
  await expect(page.getByRole('button', { name: 'Next trace' })).toBeDisabled()
  await page.getByRole('button', { name: /02 read_meter/ }).click()
  await expect(page.getByText(/"value": 38/)).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(evidenceUrl)
  await expect(page.getByText('[]', { exact: true })).toBeVisible()
  await page.goForward()
  await page.getByText('Back to items').click()
  await expect(second).toBeFocused()
  await expect(search).toHaveValue('meter-Delta')
  await expect(page.getByRole('combobox', { name: 'Filter by mode' })).toHaveValue(
    'Unsupported answer',
  )
  await page.reload()
  await expect(page.getByText('No executions yet')).toBeVisible()
  await page.goto(evidenceUrl)
  await expect(page.getByRole('heading', { name: 'Example unavailable' })).toBeVisible()
})

test('unavailable deep links preserve the URL and never open another trace', async ({ page }) => {
  const logs: string[] = []
  page.on('console', (message) => logs.push(message.text()))
  for (const path of [
    'review/unit/dev-042',
    'review/evidence',
    'judges/unknown',
    'items/closed-marker',
    'items/%ZZ',
    'items/grid%2Frun-001/steps/bogus',
  ]) {
    await page.goto('/#/' + path)
    await expect(page.getByRole('heading', { name: 'Example unavailable' })).toBeVisible()
    expect(new URL(page.url()).hash).toBe('#/' + path)
    await expect(page.getByRole('main')).toHaveText('Example unavailableBack to Overview')
    await expect(page.getByRole('region', { name: 'Transcript' })).toHaveCount(0)
    await expect(page.locator('body')).not.toContainText('closed-marker')
  }
  expect(logs.join('')).not.toContain('closed-marker')
  await page.getByText('Back to Overview').click()
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
})

for (const theme of ['light', 'dark'] as const) {
  test(
    theme + ' layout and signals stay readable in Items, spans and long traces',
    async ({ page }) => {
      await page.emulateMedia({ colorScheme: theme })
      await page.setViewportSize({ width: 1280, height: 800 })
      await page.goto('/#/items')
      await direct(page)
      await checkLayout(page)
      await page.getByText('grid/run-003').click()
      await page.getByRole('button', { name: /01 read_meter.*Truncated/ }).click()
      await expect(page.getByText('<em>Partial reading</em>')).toBeVisible()
      await expect(page.locator('pre em')).toHaveCount(0)
      await checkLayout(page)
      await page.keyboard.press('j')
      await page.getByRole('button', { name: /01 read_meter.*No result/ }).click()
      await expect(page.getByText('No tool response recorded.')).toBeVisible()
      await expect(page.getByText('No final answer recorded.')).toBeVisible()
      await expect(page.getByText('Cost unknown')).toBeVisible()
      await page.keyboard.press('j')
      const last = page.getByRole('link', { name: /80 list_meters/ })
      await last.click()
      await expect(page.getByRole('button', { name: /80 list_meters/ })).toBeFocused()
      await expect(page.getByText(/"meter": "5-1919"/)).toBeVisible()
      await page.getByText('Locate span 80').click()
      await expect(last).toBeFocused()
      await page.keyboard.press('j')
      await expect(page.getByRole('heading', { name: 'grid/run-006' })).toBeVisible()
      await expect(page.getByText(/"meter": "5-1919"/)).toHaveCount(0)
      await expect(page.getByRole('button', { name: /01 list_meters/ })).toBeInViewport()
      await page.getByText('Back to items').click()
      await page.setViewportSize({ width: 320, height: 680 })
      await checkLayout(page)
      await page.getByRole('combobox', { name: 'Filter by outcome' }).selectOption('Missing')
      await page.getByText('grid/run-004').click()
      await expect(page.getByRole('heading', { name: 'grid/run-004' })).toBeVisible()
      await expect(page.getByRole('button', { name: /01 read_meter.*No result/ })).toHaveAttribute(
        'aria-expanded',
        'false',
      )
      await page.keyboard.press('e')
      await expect(page.getByText('No tool response recorded.')).toBeVisible()
      await checkLayout(page)
      await page.getByText('Back to items').click()
      await openPicker(page, 'meters.jsonl')
      await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
      await checkLayout(page)
    },
  )
}

test('keyboard focus follows page boundaries and stays on the last tool call offline', async ({
  page,
  context,
}) => {
  await page.goto('/#/items')
  await direct(page, 'fleet.json')
  await page.evaluate(() => document.fonts.ready)
  await context.setOffline(true)
  const end = page.getByRole('link', { name: /grid\/run-025/ })
  await end.focus()
  await page.keyboard.press('j')
  await expect(page.getByRole('link', { name: /grid\/run-026/ })).toBeFocused()
  await page.keyboard.press('k')
  await expect(end).toBeFocused()
  await page.getByText('grid/run-005').click()
  const call = page.getByRole('button', { name: /80 list_meters/ })
  await call.focus()
  await page.keyboard.press('e')
  await expect(call).toHaveAttribute('aria-expanded', 'true')
  await expect(call).toBeInViewport()
  await expect(call).toBeFocused()
  const args = page.getByRole('group', { name: 'Arguments' }).last()
  await expect(args).not.toHaveAttribute('tabindex')
  const result = page.getByRole('group', { name: 'Tool result' }).last()
  await expect(result).toContainText('5-1919')
  await expect(result).toHaveAttribute('tabindex', '0')
  await result.focus()
  await page.keyboard.press('e')
  await expect(call).toHaveAttribute('aria-expanded', 'false')
  await expect(call).toBeFocused()
  await expect(call).toBeInViewport()
})

test('focused scroll panes keep arrows while J and K still move between runs', async ({ page }) => {
  await page.goto('/#/items')
  await direct(page)
  await page.getByText('grid/run-005').click()
  for (const name of ['Scroll transcript', 'Execution details']) {
    const pane = page.getByRole('region', { name, exact: true })
    await pane.focus()
    await page.keyboard.press('ArrowDown', { delay: 120 })
    await expect
      .poll(() => pane.evaluate((node) => node.scrollTop), { timeout: 2000 })
      .toBeGreaterThan(0)
    await expect(page).toHaveURL(/run-005$/)
  }
  await page.keyboard.press('j')
  await expect(page).toHaveURL(/run-006$/)
  await expect(page.getByRole('heading', { name: 'grid/run-006' })).toBeVisible()
  await page.keyboard.press('k')
  await expect(page).toHaveURL(/run-005$/)
  await expect(page.getByRole('heading', { name: 'grid/run-005' })).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect(page).toHaveURL(/run-006$/)
  await expect(page.getByRole('heading', { name: 'grid/run-006' })).toBeVisible()
})

test('two quick opposite moves return to the same trace before the next paint', async ({
  page,
}) => {
  await page.goto('/#/items')
  await direct(page)
  await page.getByText('grid/run-002').click()
  await expect(page.getByRole('heading', { name: 'grid/run-002' })).toBeVisible()
  const hashes = await page.evaluate(() =>
    ['j', 'k', 'k', 'j'].map((key) => {
      document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
      return location.hash
    }),
  )
  expect(hashes).toEqual([
    '#/items/grid%2Frun-003',
    '#/items/grid%2Frun-002',
    '#/items/grid%2Frun-001',
    '#/items/grid%2Frun-002',
  ])
  await expect(page.getByRole('heading', { name: 'grid/run-002' })).toBeVisible()
})
