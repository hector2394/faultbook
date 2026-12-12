import type { Page } from '@playwright/test'
import { checkLayout, expect, test } from './checks'

async function open(page: Page, file = 'spans.jsonl') {
  await page.getByRole('link', { name: 'Import examples' }).click()
  await page.getByText(file, { exact: true }).click()
}
async function finish(page: Page) {
  await page.getByText('Validate full file').click()
  await page.getByText('Simulate import').click()
  await page.getByText('View items').click()
  await expect(page.getByRole('table')).toBeVisible()
}

async function meters(page: Page, changes: Record<string, string> = {}) {
  await open(page, 'meters.jsonl')
  await page.getByText('Map fields').click()
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  for (const [name, path] of Object.entries(changes)) {
    await page.getByRole('combobox', { name, exact: true }).selectOption(path)
  }
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await finish(page)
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
    await open(page)
    await page.getByRole('combobox', { name: 'Sampling role' }).selectOption(role)
    await page.getByText('Validate full file').click()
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
  await open(page)
  await page.getByRole('combobox', { name: 'Sampling role' }).selectOption('test')
  await page.getByText('Validate full file').click()
  await expect(page.locator('dl dd')).toHaveText(['6', '0', '0', '0'])
})

test('shared inputs group across sources while each execution keeps its ID', async ({ page }) => {
  await page.goto('/#/items')
  await open(page)
  await finish(page)
  await open(page)
  await page.getByRole('combobox', { name: 'Source' }).selectOption('harbor')
  await finish(page)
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
    await open(page, file)
    await finish(page)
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
