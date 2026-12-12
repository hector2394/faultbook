import type { Page } from '@playwright/test'
import { checkLayout, expect, test } from './checks'
import {
  chooseExample,
  openPicker,
  importAndView,
  importMeters,
  validateFile,
  confirmImport,
  viewItems,
} from './importFlow'

async function meters(page: Page, changes: Record<string, string> = {}) {
  await importMeters(page, changes)
  await viewItems(page)
}

test('remapping the same file keeps all executions without a false match prompt', async ({
  page,
}) => {
  await page.goto('/#/items')
  await meters(page)
  const links = page.getByRole('table').getByRole('link')
  const before = await links.evaluateAll((nodes) => nodes.map((node) => node.getAttribute('href')))
  await meters(page, { 'Execution ID': '' })
  await expect(page.getByText('3 of 3 executions')).toBeVisible()
  expect(
    await links.evaluateAll((nodes) => nodes.map((node) => node.getAttribute('href'))),
  ).toEqual(before)
})

test('only a confirmed reserved import affects aggregate replay counts', async ({ page }) => {
  await page.goto('/#/items')
  for (const [role, action, unchanged] of [
    ['test', 'Cancel', 0],
    ['test', 'Finish simulation', 0],
    ['test', 'Finish simulation', 6],
    ['audit', 'Finish simulation', 6],
  ] as const) {
    await chooseExample(page)
    await page.getByRole('combobox', { name: 'Sampling role' }).selectOption(role)
    await validateFile(page)
    await expect(page.getByText('Validation complete')).toBeVisible()
    await expect(page.locator('dl dd')).toHaveText([
      String(6 - unchanged),
      String(unchanged),
      '0',
      '0',
    ])
    await page.getByText(action, { exact: true }).click()
    if (action !== 'Cancel') await page.getByText('View items').click()
    await expect(page.getByText('No executions yet')).toBeVisible()
    await expect(page.getByRole('table')).toHaveCount(0)
  }
  await page.reload()
  await chooseExample(page)
  await page.getByRole('combobox', { name: 'Sampling role' }).selectOption('test')
  await validateFile(page)
  await expect(page.locator('dl dd')).toHaveText(['6', '0', '0', '0'])
})

test('shared inputs group across sources while each execution keeps its ID', async ({ page }) => {
  await page.goto('/#/items')
  await chooseExample(page)
  await importAndView(page)
  await chooseExample(page)
  await page.getByRole('combobox', { name: 'Source' }).selectOption('harbor')
  await importAndView(page)
  await page.getByRole('searchbox').fill('Delta')
  await expect(page.getByRole('table').getByText('4 runs')).toHaveCount(4)
  await page.getByRole('combobox', { name: 'Filter by signal' }).selectOption('Shared input')
  await expect(page.getByText('4 of 12 executions')).toBeVisible()
  await page.getByText('harbor/run-002').click()
  await expect(page.getByText('harbor/meter-Delta')).toBeVisible()
  await expect(page.getByText('4 runs across 2 sources')).toBeVisible()
  await page.getByText('Back to items').click()
  await expect(page.getByText('grid/run-001')).toBeVisible()
  await checkLayout(page)
})

async function resolve(page: Page, choice: string, reason: string) {
  const opener = page.getByRole('button', { name: 'Resolve conflict' })
  await expect(opener).toBeVisible()
  await opener.click()
  const dialog = page.getByRole('dialog')
  const submit = dialog.getByRole('button', { name: 'Record decision' })
  await expect(submit).toBeDisabled()
  await dialog.getByRole('combobox', { name: 'Use evidence from' }).selectOption({ label: choice })
  const note = dialog.getByRole('textbox', { name: 'Reason' })
  await note.fill('   ')
  await expect(submit).toBeDisabled()
  await note.fill(reason)
  await checkLayout(page)
  await submit.click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Edit decision' })).toBeFocused()
}

test('JSONL decisions need a reason, preserve old links and reopen on changed evidence', async ({
  page,
}) => {
  await page.goto('/#/items')
  await meters(page)
  await meters(page, { 'Input ID': '/input/id', 'Ordered evidence': '' })
  const id = 'grid/90071992547409931234'
  await page.getByText(id, { exact: true }).click()
  const reason = 'Checked the <b>original</b> meter call.'
  await resolve(page, 'rows · v1', reason)
  await expect(page.getByText(reason).locator('b')).toHaveCount(0)
  await expect(page.getByText('Selected evidence · rows · v1')).toBeVisible()
  await page.getByText('Inspect version 1').click()
  await page.getByRole('link', { name: /01 read_meter/ }).click()
  const link = page.url()
  await page.getByText('Back to items').click()
  await expect(page.getByRole('table').getByText('Resolved conflict')).toBeVisible()
  await page.getByRole('combobox', { name: 'Filter by signal' }).selectOption('Resolved conflict')
  await expect(page.getByText('1 of 3 executions')).toBeVisible()
  await expect(page.getByText(id, { exact: true })).toBeVisible()
  await meters(page, { 'Input ID': '/input.id', 'Ordered evidence': '/calls' })
  await page.getByText(id, { exact: true }).click()
  await expect(page.getByText(reason)).toBeVisible()
  await page.getByText('Back to items').click()
  await meters(page, { Metadata: '/meta/cached' })
  await page.getByText(id, { exact: true }).click()
  await expect(page.getByText('New evidence needs review.')).toBeVisible()
  await expect(page.getByText(reason)).toBeVisible()
  await page.goto(link)
  await expect(page.getByRole('group', { name: 'Tool result' })).toContainText('MW')
})

test('OTLP decision survives navigation, can be edited and keeps both answers', async ({
  page,
}) => {
  await page.goto('/#/items')
  for (const file of ['logs.jsonl', 'spans.jsonl']) {
    await chooseExample(page, file)
    await importAndView(page)
  }
  await page.getByText('grid/run-003').click()
  await page.setViewportSize({ width: 320, height: 680 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await resolve(page, 'logs', 'Confirmed log entry.')
  const edit = page.getByRole('button', { name: 'Edit decision' })
  await edit.click()
  await page.getByRole('textbox', { name: 'Reason' }).fill('Discard this note.')
  await page.keyboard.press('Escape')
  await expect(page.getByText('Confirmed log entry.')).toBeVisible()
  await edit.click()
  await page.getByRole('combobox', { name: 'Use evidence from' }).selectOption({ label: 'spans' })
  await page.getByRole('textbox', { name: 'Reason' }).fill('Confirmed span.')
  await page.getByText('Record decision').click()
  await page.getByText('Back to items').click()
  await page.getByText('grid/run-003').click()
  await expect(page.getByText('Selected evidence · spans')).toBeVisible()
  await expect(page.getByText('Confirmed span.')).toBeVisible()
  await expect(page.getByText(/Ridge 3 produced/)).toHaveCount(2)
  await checkLayout(page)
})

test('different inputs under the same ID require review even for separate runs', async ({
  page,
}) => {
  await page.goto('/#/items')
  await meters(page)
  await openPicker(page, 'extended.jsonl')
  await page
    .getByRole('combobox', { name: 'Input', exact: true })
    .selectOption('/messages/1/content')
  await page.getByRole('combobox', { name: 'Execution ID' }).selectOption('')
  await page.getByRole('checkbox', { name: /I reviewed/ }).check()
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await validateFile(page)
  const choices = page.getByRole('combobox', { name: /Match for/ })
  await expect(choices).toHaveCount(3)
  for (const choice of await choices.all()) await choice.selectOption('separate')
  await page.getByText('Review import').click()
  await expect(page.getByText(/6 executions need input ID review/)).toBeVisible()
  await expect(page.locator('dl dd')).toHaveText(['3', '0', '0', '0'])
  await checkLayout(page)
  await confirmImport(page)
  await viewItems(page)
  await page.getByRole('combobox', { name: 'Filter by signal' }).selectOption('Input ID conflict')
  await page.getByRole('searchbox').fill('North Pier')
  await expect(page.getByText('2 of 6 executions')).toBeVisible()
  const table = page.getByRole('table')
  await expect(table.getByText('Input ID conflict')).toHaveCount(2)
  await expect(table.getByText(/\d+ runs/)).toHaveCount(0)
  await page.setViewportSize({ width: 320, height: 680 })
  await checkLayout(page)
  await page.getByText('grid/changed-row-1').click()
  await expect(page.getByText(/Different inputs share this ID/)).toBeVisible()
  await checkLayout(page)
  await page.getByRole('link', { name: /Compare with grid\/90071992547409931234/ }).click()
  await expect(page.getByRole('heading', { name: 'grid/90071992547409931234' })).toBeVisible()
  await expect(page.getByText('grid/90071992547409931233')).toBeVisible()
  await page.getByText('Back to items').click()
  await expect(page.getByText('2 of 6 executions')).toBeVisible()
  await expect(page.getByRole('link', { name: /grid\/90071992547409931234/ })).toBeFocused()
})

test('OTLP answer links pin the batch through step inspection, decisions and browser history', async ({
  page,
}) => {
  await page.goto('/#/items')
  for (const file of ['spans.jsonl', 'logs.jsonl']) {
    await chooseExample(page, file)
    await importAndView(page)
  }
  await page.getByText('grid/run-003').click()
  await resolve(page, 'spans', 'Use the span.')
  const toolSpan = page.getByRole('link', { name: /01 read_meter/ })
  await page.getByRole('button', { name: /01 read_meter/ }).click()
  await page.getByText('Locate span 1').click()
  await expect(toolSpan).toBeFocused()
  await expect(page.getByText('Selected evidence · spans')).toBeVisible()
  const logs = page.getByRole('link', { name: 'Inspect logs' })
  await expect(logs).toHaveAttribute('href', '#/items/grid%2Frun-003/batches/logs')
  await logs.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Ridge 3 produced 17 MWh.', { exact: true })).toBeVisible()
  await expect(page.getByText(/13 MWh/)).toHaveCount(0)
  await page.getByRole('link', { name: /01 read_meter/ }).click()
  await expect(page).toHaveURL(/batches\/logs\/steps\/span-read-1$/)
  await expect(page.getByRole('group', { name: 'Tool result' })).toContainText('Partial reading')
  const linked = page.url()
  await page.getByRole('link', { name: 'Compare answers' }).click()
  await page.getByRole('link', { name: 'Inspect spans' }).click()
  await expect(page.getByText('Ridge 3 produced 13 MWh.', { exact: true })).toBeVisible()
  await page.goBack()
  await page.goBack()
  await expect(page).toHaveURL(linked)
  await expect(page.getByRole('group', { name: 'Tool result' })).toBeVisible()
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.setViewportSize({ width: 320, height: 680 })
  await checkLayout(page)
  const invalid = linked.replace('/logs/', '/missing/')
  await page.goto(invalid)
  await expect(page.getByRole('heading', { name: 'Example unavailable' })).toBeVisible()
  await expect(page).toHaveURL(invalid)
})
