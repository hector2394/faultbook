import type { Page } from '@playwright/test'
import { checkLayout, expect, test } from './checks'

async function openPicker(page: Page, file: string) {
  await page.getByRole('link', { name: 'Import examples' }).click()
  await page.getByText(file, { exact: true }).click()
  await page.getByRole('button', { name: 'Map fields' }).click()
  await expect(page.getByRole('heading', { name: 'Map fields' })).toBeFocused()
}

async function finish(page: Page) {
  await page.getByRole('button', { name: 'Simulate import' }).click()
  await expect(page.getByRole('heading', { name: 'Import summary' })).toBeFocused()
  await page.getByRole('link', { name: 'View items' }).click()
}

test('map the system answer from nested JSONL, keep references separate and reuse safe paths', async ({
  page,
}) => {
  await page.goto('/#/items')
  await openPicker(page, 'meters.jsonl')
  const submit = page.getByRole('button', { name: 'Validate full file' })
  const response = page.getByRole('combobox', { name: 'Actual response' })
  const confirm = page.getByRole('checkbox', { name: /I confirm/ })
  await expect(submit).toBeDisabled()
  await response.selectOption('/output')
  await expect(page.getByRole('alert')).toContainText('reference')
  await expect(confirm).toBeDisabled()
  await page.getByRole('button', { name: 'Use /result/text as Actual response' }).click()
  await expect(response).toHaveValue('/result/text')
  await expect(submit).toBeDisabled()
  await confirm.check()
  const input = page.getByRole('combobox', { name: 'Input', exact: true })
  await input.selectOption('/messages/1/content')
  await expect(confirm).not.toBeChecked()
  await input.selectOption('/messages')
  await expect(page.getByRole('combobox', { name: 'Execution ID' })).toHaveValue('/run~1id~0')
  await confirm.check()
  await checkLayout(page)
  await submit.click()
  await finish(page)
  await expect(page.getByRole('row')).toHaveCount(4)
  await page.getByText('grid/90071992547409931234', { exact: true }).click()
  await expect(page.getByText('North Pier reported 12 MW.')).toBeVisible()
  await expect(page.getByText('The reference is 14 MW.')).toBeVisible()
  await expect(page.getByText('grid/90071992547409931233')).toBeVisible()
  await page.keyboard.press('j')
  await expect(page.getByText(/Execution stopped/)).toBeVisible()
  await page.keyboard.press('j')
  await expect(page.getByText('No final answer recorded.')).toBeVisible()
  await expect(page.getByText('The reference is 14 MW.')).toBeVisible()
  await page.getByText('Back to items').click()
  await openPicker(page, 'extended.jsonl')
  await expect(page.getByText('Reused v1')).toBeVisible()
  await expect(response).toHaveValue('/result/text')
  await confirm.check()
  await expect(submit).toBeDisabled()
  await page.getByRole('checkbox', { name: /I reviewed/ }).check()
  await submit.click()
  await finish(page)
  await expect(page.getByText('3 of 3 executions')).toBeVisible()
  await expect(page.getByRole('table')).not.toContainText('/meta/region')
})

test('cancel validation or fail on the last line without changing the existing list, retry once', async ({
  page,
}) => {
  await page.goto('/#/import')
  await page.getByText('Validate full file').click()
  await finish(page)
  const before = await page.getByRole('table').innerText()
  await openPicker(page, 'late-error.jsonl')
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  await page.getByRole('checkbox').check()
  await page.getByText('Validate full file').click()
  await expect(page.getByRole('alert')).toContainText('Line 403')
  await page.getByText('Retry corrected example').click()
  await expect(page.getByRole('progressbar')).toBeVisible()
  await page.getByRole('link', { name: 'Cancel' }).click()
  await expect(page.getByRole('table')).toBeVisible()
  expect(await page.getByRole('table').innerText()).toBe(before)
  await openPicker(page, 'late-error.jsonl')
  await expect(page.getByRole('combobox', { name: 'Actual response' })).toHaveValue('')
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  await page.getByRole('checkbox').check()
  await page.getByText('Validate full file').click()
  await page.getByText('Retry corrected example').click()
  await finish(page)
  await expect(page.getByText('409 of 409 executions')).toBeVisible()
  await page.getByText('Next page').click()
  await expect(page.getByText('26–50 of 409')).toBeVisible()
})

test('reserved batches show only counts and safe errors, including on a narrow dark screen', async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 680 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.goto('/#/import')
  await page.getByText('late-error.jsonl').click()
  await page.getByRole('combobox', { name: 'Sampling role' }).selectOption('audit')
  const main = page.getByRole('main')
  await expect(main).toContainText('Reserved batch')
  await expect(main).not.toContainText('Map fields')
  await checkLayout(page)
  await page.getByText('Validate full file').click()
  await expect(page.getByRole('alert')).toContainText('1 missing field')
  await expect(main).not.toContainText(/Line 403|\/result|North Pier|9007199|response path/)
  await checkLayout(page)
  await page.getByText('Retry corrected example').click()
  await page.getByText('Finish simulation').click()
  await page.getByText('View items').click()
  await expect(page.getByText('No executions yet')).toBeVisible()
  await expect(page.getByRole('searchbox')).toHaveCount(0)
  await checkLayout(page)
})

test('correct a mapping and compare prior evidence without changing the execution link', async ({
  page,
}) => {
  await page.goto('/#/items')
  await openPicker(page, 'meters.jsonl')
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  for (const [field, path] of [
    ['Execution error', '/error'],
    ['Missing outcome', '/missing'],
  ] as const) {
    const menu = page.getByRole('combobox', { name: field })
    await expect(menu).toHaveAttribute('required', '')
    await menu.selectOption('')
    await expect(page.getByRole('alert')).toContainText(field)
    await expect(page.getByRole('checkbox', { name: /I confirm/ })).toBeDisabled()
    await menu.selectOption(path)
  }
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await page.getByText('Validate full file').click()
  await finish(page)
  const id = 'grid/90071992547409931234'
  const original = await page.getByRole('link', { name: new RegExp(id + '$') }).getAttribute('href')
  await openPicker(page, 'meters.jsonl')
  await page.getByRole('combobox', { name: 'Input ID' }).selectOption('/input/id')
  await page.getByRole('combobox', { name: 'Ordered evidence' }).selectOption('')
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await page.getByText('Validate full file').click()
  await expect(page.locator('dl div').filter({ hasText: 'conflicting' }).locator('dd')).toHaveText(
    '3',
  )
  await expect(page.getByText(/Conflicts remain unresolved/)).toBeVisible()
  await finish(page)
  await page.getByRole('combobox', { name: 'Filter by signal' }).selectOption('Conflict')
  await expect(page.getByText('3 of 3 executions')).toBeVisible()
  await expect(page.getByRole('link', { name: new RegExp(id + '$') })).toHaveAttribute(
    'href',
    original!,
  )
  await page.getByText(id, { exact: true }).click()
  await expect(page.getByText('grid/pier', { exact: true })).toBeVisible()
  await expect(page.getByText('rows · v2', { exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: /01 read_meter/ })).toHaveCount(0)
  await page.getByText('Previous values · rows · v1').click()
  await expect(page.getByRole('group', { name: 'Input ID' })).toHaveText(
    'grid/90071992547409931233',
  )
  await expect(page.getByRole('group', { name: 'Ordered evidence' })).toContainText('read_meter')
  await checkLayout(page)
  await page.setViewportSize({ width: 320, height: 680 })
  await checkLayout(page)
})

test('check new nested fields and decide anonymous matches individually before updating Items', async ({
  page,
}) => {
  await page.goto('/#/items')
  await openPicker(page, 'meters.jsonl')
  await page.getByRole('combobox', { name: 'Execution ID' }).selectOption('')
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await page.getByText('Validate full file').click()
  await finish(page)
  const original = await page.getByRole('table').innerText()
  async function review() {
    await openPicker(page, 'extended.jsonl')
    for (const name of ['channel', 'region']) {
      const row = page.getByRole('main').getByRole('listitem').filter({ hasText: name })
      await expect(row).toContainText('String')
      await expect(row).toContainText('New · private')
      await expect(row.getByRole('button')).toHaveCount(0)
    }
    await page.getByRole('checkbox', { name: /I reviewed/ }).check()
    await page.getByRole('checkbox', { name: /I confirm/ }).check()
    await page.getByText('Validate full file').click()
    await expect(page.getByRole('heading', { name: 'Review possible matches' })).toBeFocused()
  }
  await review()
  await checkLayout(page)
  const matches = page.getByRole('combobox', { name: /Match for/ })
  await expect(matches).toHaveCount(3)
  await matches.first().selectOption('separate')
  await page.getByRole('link', { name: 'Cancel' }).click()
  await expect(page.getByRole('table')).toBeVisible()
  expect(await page.getByRole('table').innerText()).toBe(original)
  await page.setViewportSize({ width: 320, height: 680 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await review()
  await expect(matches.first()).toHaveValue('')
  await matches.first().selectOption('grid/rows-row-1')
  await matches.nth(1).selectOption('separate')
  await expect(page.getByText('Review import')).toBeDisabled()
  await matches.last().selectOption('grid/rows-row-3')
  await checkLayout(page)
  await page.getByText('Review import').click()
  await finish(page)
  await expect(page.getByText('4 of 4 executions')).toBeVisible()
  await expect(page.getByText('grid/changed-row-2')).toBeVisible()
  await expect(page.getByRole('table')).not.toContainText(/channel|region|90071992547409931234/)
})

test('show complete candidate IDs outside narrow menus and reset decisions when going back', async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 680 })
  await page.goto('/#/items')
  await openPicker(page, 'meters.jsonl')
  await page.getByRole('combobox', { name: 'Actual response' }).selectOption('/result/text')
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await page.getByText('Validate full file').click()
  await finish(page)
  await openPicker(page, 'extended.jsonl')
  await page.getByRole('combobox', { name: 'Execution ID' }).selectOption('')
  await page.getByRole('checkbox', { name: /I reviewed/ }).check()
  await page.getByRole('checkbox', { name: /I confirm/ }).check()
  await page.getByText('Validate full file').click()
  const first = page.getByRole('combobox', { name: /Match for/ }).first()
  const id = 'grid/90071992547409931234'
  await first.selectOption(id)
  await expect(page.getByText(id, { exact: true })).toBeVisible({ timeout: 1500 })
  await checkLayout(page)
  await page.getByRole('button', { name: 'Back' }).click()
  await expect(page.getByRole('combobox', { name: 'Execution ID' })).toHaveValue('')
  await page.getByText('Validate full file').click()
  await expect(first).toHaveValue('')
  await expect(page.getByText('Review import')).toBeDisabled()
})
