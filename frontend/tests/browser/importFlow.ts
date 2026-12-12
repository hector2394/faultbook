import type { Page } from '@playwright/test'
import { checkLayout, expect } from './checks'

export async function chooseExample(page: Page, file = 'spans.jsonl') {
  await page.getByRole('link', { name: 'Import examples' }).click()
  await page.getByText(file, { exact: true }).click()
}

export async function openPicker(page: Page, file: string) {
  await chooseExample(page, file)
  await page.getByRole('button', { name: 'Map fields' }).click()
  await expect(page.getByRole('heading', { name: 'Map fields' })).toBeFocused()
}

export async function validateFile(page: Page) {
  await page.getByRole('button', { name: 'Validate full file' }).click()
}

export async function confirmImport(page: Page) {
  await page.getByRole('button', { name: 'Simulate import' }).click()
  const summary = page.getByRole('heading', { name: 'Import summary' })
  await expect(summary).toBeVisible()
  await expect(summary).toBeFocused()
}

export async function viewItems(page: Page) {
  await page.getByRole('link', { name: 'View items' }).click()
  await expect(page.getByRole('table')).toBeVisible()
}

export async function importAndView(page: Page) {
  await validateFile(page)
  await confirmImport(page)
  await viewItems(page)
}

export async function importMeters(page: Page, changes: Record<string, string>) {
  await openPicker(page, 'meters.jsonl')
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  for (const [name, path] of Object.entries(changes)) {
    await page.getByRole('combobox', { name, exact: true }).selectOption(path)
  }
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await validateFile(page)
  await confirmImport(page)
}

export async function importDisputedInputs(page: Page) {
  await page.goto('/#/items')
  await importMeters(page, {})
  await viewItems(page)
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
}
