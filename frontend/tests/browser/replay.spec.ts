import type { Page } from '@playwright/test'
import { checkLayout, expect, test } from './checks'
import {
  chooseExample,
  openPicker,
  importMeters,
  importAndView,
  validateFile,
  confirmImport,
  viewItems,
} from './importFlow'

const id = 'grid/90071992547409931234'
async function loadMeters(page: Page, withEvidence: boolean) {
  await importMeters(page, {
    'Ordered evidence': withEvidence ? '/calls' : '',
    'Input ID': withEvidence ? '/input.id' : '/input/id',
  })
}

async function viewTrace(page: Page) {
  await viewItems(page)
  await page.getByText(id, { exact: true }).click()
}

test('replay keeps earlier links and lets the reader inspect either version without choosing a winner', async ({
  page,
}) => {
  await page.goto('/#/items')
  await loadMeters(page, true)
  await viewTrace(page)
  const span = page.getByRole('link', { name: /01 read_meter/ })
  await span.click()
  await expect(page.getByRole('button', { name: /01 read_meter/ })).toBeFocused()
  const oldURL = page.url()
  await page.getByText('Back to items').click()
  await loadMeters(page, false)
  await viewItems(page)
  const search = page.getByRole('searchbox', { name: 'Search items' })
  for (const input of ['grid/90071992547409931233', 'grid/pier']) {
    await search.fill(input)
    await expect(page.getByText('3 of 3 executions')).toBeVisible()
  }
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await page.getByText(id, { exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Compare mappings' })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Transcript' })).toHaveCount(0)
  const comparison = page.getByRole('region', { name: 'Mapping comparison' })
  const comparisonURL = page.url()
  await comparison.focus()
  await page.keyboard.press('ArrowDown')
  await expect(page).toHaveURL(comparisonURL)
  await expect(comparison).toContainText('grid/90071992547409931233')
  await checkLayout(page)
  await page.getByRole('link', { name: 'Inspect version 2' }).click()
  await expect(page.getByText('No spans recorded.')).toBeVisible()
  await expect(page).toHaveURL(/versions\/2$/)
  await page.goBack()
  await page.getByRole('link', { name: 'Inspect version 1' }).click()
  await span.click()
  await expect(page).toHaveURL(/versions\/1\/steps\/span-lookup$/)
  await expect(page.getByRole('group', { name: 'Tool result' })).toContainText('MW')
  await page.getByText('Back to items').click()
  await loadMeters(page, true)
  await expect(page.locator('dl div').filter({ hasText: 'unchanged' }).locator('dd')).toHaveText(
    '3',
  )
  await expect(page.locator('dl div').filter({ hasText: 'conflicting' }).locator('dd')).toHaveText(
    '0',
  )
  await viewItems(page)
  await page.goto(oldURL)
  await expect(page.getByRole('button', { name: /01 read_meter/ })).toBeFocused()
  await expect(page.getByRole('group', { name: 'Tool result' })).toContainText('MW')
  await expect(page.getByText('grid/90071992547409931233', { exact: true })).toBeVisible()
  await expect(page).toHaveURL(oldURL)
  await page.getByRole('link', { name: 'Compare mappings' }).click()
  await expect(page.getByRole('link', { name: /Inspect version/ })).toHaveCount(2)
  await page.setViewportSize({ width: 320, height: 680 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await checkLayout(page)
  const previous = await page.getByRole('button', { name: 'Previous trace' }).boundingBox()
  const next = await page.getByRole('button', { name: 'Next trace' }).boundingBox()
  expect(previous).not.toBeNull()
  expect(next).not.toBeNull()
  expect(previous?.y).toBe(next?.y)
})

test('reimporting under another role preserves both roles and keeps reserved imports out', async ({
  page,
}) => {
  await page.goto('/#/items')
  for (const role of ['development', 'challenge', 'audit']) {
    await page.getByRole('link', { name: 'Import examples' }).click()
    await page.getByRole('combobox', { name: 'Sampling role' }).selectOption(role)
    await validateFile(page)
    if (role === 'audit') await page.getByText('Finish simulation').click()
    else await confirmImport(page)
    await viewItems(page)
  }
  await expect(page.getByText('6 of 6 executions')).toBeVisible()
  await page.getByText('grid/run-001').click()
  const details = page.getByRole('region', { name: 'Execution details' })
  await expect(details).toContainText('Development')
  await expect(details).toContainText('Challenge')
  await expect(details).not.toContainText(/audit/i)
  await checkLayout(page)
})

test('shows disputed inputs and signals without preferring the latest mapping', async ({
  page,
}) => {
  await page.goto('/#/items')
  await loadMeters(page, true)
  await viewItems(page)
  for (const input of ['', '/input/id']) {
    await openPicker(page, 'meters.jsonl')
    await page.getByRole('combobox', { name: 'Input ID' }).selectOption(input)
    await page
      .getByRole('combobox', { name: 'Input', exact: true })
      .selectOption('/messages/1/content')
    await page.getByRole('checkbox', { name: /I confirm/ }).check()
    await importAndView(page)
  }
  await expect(page.getByText('Conflicting inputs', { exact: true })).toHaveCount(3)
  await page.getByRole('combobox', { name: 'Filter by signal' }).selectOption('Provisional input')
  await page.getByRole('searchbox').fill('Use the most recent reading')
  await expect(page.getByText('3 of 3 executions')).toBeVisible()
  await expect(page.getByRole('table').getByText('Provisional input')).toHaveCount(3)
})

test('keeps OTLP answers next to their sources when logs arrive before spans', async ({ page }) => {
  await page.goto('/#/items')
  for (const file of ['logs.jsonl', 'spans.jsonl', 'fleet.json']) {
    await chooseExample(page, file)
    await importAndView(page)
  }
  await page.getByText('grid/run-003').click()
  const transcript = page.getByRole('region', { name: 'Transcript' })
  await expect(
    transcript.getByRole('heading', { name: 'Conflicting answers · unresolved' }),
  ).toBeVisible()
  await expect(transcript.getByText(/produced \d+ MWh/)).toHaveText([
    'logs · Ridge 3 produced 17 MWh.',
    'scale · Ridge 3 produced 13 MWh.',
    'spans · Ridge 3 produced 13 MWh.',
  ])
})

test('a saved JSONL step keeps its original reference after enrichment', async ({ page }) => {
  await page.goto('/#/items')
  await importMeters(page, { Reference: '' })
  await viewTrace(page)
  const span = page.getByRole('link', { name: /01 read_meter/ })
  await span.click()
  await expect(page).toHaveURL(/steps\/span-lookup$/)
  const saved = page.url()
  await page.getByText('Back to items').click()
  await importMeters(page, { Reference: '/output' })
  await expect(page.locator('dl dd')).toHaveText(['0', '0', '3', '0'])
  await viewItems(page)
  await expect(page.getByRole('table').getByText('Conflict')).toHaveCount(0)
  await page.goto(saved)
  await expect(page.getByText('rows · v1')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Reference' })).toHaveCount(0)
  await expect(page.getByRole('group', { name: 'Tool result' })).toContainText('MW')
  await expect(page.getByText(/unresolved/i)).toHaveCount(0)
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.setViewportSize({ width: 320, height: 680 })
  await checkLayout(page)
  await page.getByRole('link', { name: 'View latest mapping' }).click()
  await expect(page.getByText('The reference is 14 MW.')).toBeVisible()
  await span.click()
  await expect(page).toHaveURL(/versions\/2\/steps\/span-lookup$/)
  await expect(page.getByText('The reference is 14 MW.')).toBeVisible()
  await page.getByRole('link', { name: 'View version 1' }).click()
  await expect(page).toHaveURL(/versions\/1$/)
  await expect(page.getByRole('heading', { name: 'Reference' })).toHaveCount(0)
})

test('switching OTLP evidence shows only the cost reported in that batch', async ({ page }) => {
  await page.goto('/#/items')
  for (const file of ['spans.jsonl', 'logs.jsonl']) {
    await chooseExample(page, file)
    await importAndView(page)
  }
  await page.getByText('grid/run-002').click()
  await expect(page.getByText('$0.0032 reported')).toBeVisible()
  await page.getByRole('link', { name: 'View spans' }).click()
  await expect(page.getByText('Cost unknown')).toBeVisible()
  await page.getByRole('link', { name: /02 read_meter/ }).click()
  await expect(page).toHaveURL(/batches\/spans\/steps\/span-read-2$/)
  await expect(page.getByRole('button', { name: /02 read_meter/ })).toBeFocused()
  await page.getByRole('link', { name: 'View logs' }).click()
  await expect(page.getByText('$0.0032 reported')).toBeVisible()
  await page.goBack()
  await expect(page.getByText('Cost unknown')).toBeVisible()
})
