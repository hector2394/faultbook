import { checkLayout, expect, test } from './checks'
import { importDisputedInputs, importMeters, viewItems } from './importFlow'

const original = 'grid/90071992547409931234'
const separate = 'grid/changed-row-1'

test('returning from a comparison outside the search restores the visible row and focus', async ({
  page,
}) => {
  await importDisputedInputs(page)
  const search = page.getByRole('searchbox')
  await search.fill(separate)
  const link = page.getByRole('link', { name: separate })
  await link.click()
  await page.getByRole('link', { name: 'Compare with ' + original }).click()
  await expect(page.getByRole('heading', { name: original })).toBeVisible()
  await page.getByText('Back to items').click()
  await expect(search).toHaveValue(separate)
  await expect(page.getByText('1 of 6 executions')).toBeVisible()
  await expect(link).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: separate })).toBeVisible()
  await page.goBack()
  await expect(link).toBeFocused()
})

test('a third import retains warnings and comparison links until a mapping is chosen', async ({
  page,
}) => {
  await importDisputedInputs(page)
  await importMeters(page, { Input: '/messages/1/content', 'Execution ID': '/run~1id~0' })
  await expect(page.locator('dl dd')).toHaveText(['0', '0', '0', '3'])
  await expect(page.getByText(/6 executions need input ID review/)).toBeVisible()
  await viewItems(page)
  const filter = page.getByRole('combobox', { name: 'Filter by signal' })
  await filter.selectOption('Input ID conflict')
  const warnings = page.getByRole('table').getByText('Input ID conflict')
  await expect(warnings).toHaveCount(6)
  await page.getByText(original, { exact: true }).click()
  await expect(page.getByRole('link', { name: 'Compare with ' + separate })).toHaveCount(1)
  await page.setViewportSize({ width: 320, height: 680 })
  await checkLayout(page)
  await page.getByRole('button', { name: 'Resolve conflict' }).click()
  await page
    .getByRole('combobox', { name: 'Use evidence from' })
    .selectOption({ label: 'rows · v3' })
  await page.getByRole('textbox', { name: 'Reason' }).fill('Use the user message for both runs.')
  await page.getByRole('button', { name: 'Record decision' }).click()
  await expect(page.getByRole('link', { name: 'Compare with ' + separate })).toHaveCount(0)
  await page.getByText('Back to items').click()
  await expect(filter).toHaveValue('Input ID conflict')
  await expect(page.getByText('4 of 6 executions')).toBeVisible()
  await expect(warnings).toHaveCount(4)
  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(page.getByText('2 runs')).toHaveCount(2)
})
