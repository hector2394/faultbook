import { expect } from '@playwright/test'
import { holdNext, itemLinks, test, uploadEvidence } from './evidence-fixtures'

test('searches development previews and keeps the selected filter on return', async ({
  workspace: { page },
}) => {
  const row = { input: 'Meter reading', run: 'meter-1', result: '8' }
  await uploadEvidence(page, 'first.jsonl', row)
  await uploadEvidence(page, 'second.jsonl', { ...row, result: '10' })
  await uploadEvidence(page, 'third.jsonl', { input: 'Other input', run: 'meter-2', result: '9' })
  await itemLinks(page, 2)
  const links = page.getByRole('list', { name: 'Executions' }).getByRole('link')
  await page.keyboard.press('j')
  await expect(links.first()).toBeFocused()
  await page.keyboard.press('ArrowDown')
  await expect(links.last()).toBeFocused()
  await page.keyboard.press('k')
  await expect(links.first()).toBeFocused()
  const search = page.getByRole('searchbox')
  await page.setViewportSize({ width: 320, height: 480 })
  await page.addStyleTag({ content: 'html { font-size: 200% } body { font-size: 0.875rem }' })
  await search.fill('meter')
  await page.getByLabel('Filter executions').selectOption('conflict')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(links).toHaveCount(1)
  await expect(links).toContainText('Meter reading')
  await expect(links).toContainText('Conflict')
  await expect(links).toBeFocused()
  await expect(links).toBeInViewport()
  await links.press('Enter')
  const items = page.getByRole('link', { name: 'Items', exact: true })
  await expect(items).toHaveAttribute('aria-current', 'location')
  await page.getByRole('link', { name: 'Back to items' }).click()
  await expect(items).toHaveAttribute('aria-current', 'page')
  await expect(search).toHaveValue('meter')
  await expect(links).toHaveCount(1)
  await search.fill('absent')
  await search.press('Enter')
  const empty = page.getByText('No matching executions on this page.')
  await expect(empty).toBeVisible()
  await expect(empty).toBeInViewport({ ratio: 1 })
})

test('holding Enter to search waits for a new press before opening the first result', async ({
  workspace: { page },
}) => {
  await uploadEvidence(page, 'reading.jsonl', { input: 'Meter reading', run: 'meter', result: '8' })
  await itemLinks(page, 1)
  await page.getByRole('searchbox').fill('meter')
  const result = page.getByRole('list', { name: 'Executions' }).getByRole('link')
  await page.keyboard.down('Enter')
  await expect(result).toBeFocused()
  await page.keyboard.down('Enter')
  await page.keyboard.up('Enter')
  await expect(result).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: 'Back to items' })).toBeVisible()
})

test('retrying a search clears the old error and keeps a new draft in focus', async ({
  workspace: { page },
}) => {
  await expect(page.getByText('No executions yet')).toBeVisible()
  const search = page.getByRole('searchbox')
  const path = '**/api/items/search'
  await page.route(path, (route) => route.fulfill({ status: 503 }), { times: 1 })
  await search.fill('meter')
  await search.press('Enter')
  await expect(page.getByRole('alert')).toHaveText('Could not load Items.')
  await page.route(
    path,
    async (route) => {
      await expect(search).toHaveValue('other')
      await route.abort()
    },
    { times: 1 },
  )
  await page.getByRole('button', { name: 'Try again' }).press('Enter')
  await expect(page.getByText('Loading executions…')).toBeVisible()
  await search.fill('other')
  await expect(page.getByRole('alert')).toHaveText('Could not load Items.')
  await expect(search).toBeFocused()
  await search.fill('meter')
  const release = await holdNext(page, path)
  await search.press('Enter')
  await expect(page.getByText('Loading executions…')).toBeVisible()
  await expect(page.getByRole('alert')).toBeHidden()
  await search.fill('other')
  release()
  await expect(page.getByText('No matching executions on this page.')).toBeVisible()
  await expect(search).toHaveValue('other')
  await expect(search).toBeFocused()
})

test('the page source does not call workspace data fictional', async ({ workspace: { page } }) => {
  const descriptions = page.locator('meta[name="description"], meta[property="og:description"]')
  await expect(descriptions).toHaveCount(2)
  for (const description of await descriptions.all())
    await expect(description).not.toHaveAttribute('content', /fictional/)
})

test('paging starts at the first result and returning restores the opened row', async ({
  workspace: { page },
}) => {
  await uploadEvidence(
    page,
    'meters.jsonl',
    Array.from({ length: 28 }, (_, i) => ({
      input: 'Meter reading ' + i,
      run: 'meter-' + i,
      result: '8',
    })),
  )
  await itemLinks(page, 25)
  await page.setViewportSize({ width: 320, height: 568 })
  const next = page.getByRole('button', { name: 'Next', exact: true })
  await expect(next).toBeInViewport()
  const filter = page.getByLabel('Filter executions')
  await filter.selectOption('error')
  await expect(next).toBeDisabled()
  await expect(page.getByRole('status')).toContainText('Search to apply')
  await filter.selectOption('all')
  await page.route('**/api/items/search', (route) => route.abort(), { times: 1 })
  await next.click()
  await expect(page.getByRole('alert')).toHaveText('Could not load Items.')
  const retry = page.getByRole('button', { name: 'Try again' })
  await expect(retry).toBeVisible()
  await retry.press('Enter')
  const links = page.getByRole('list', { name: 'Executions' }).getByRole('link')
  await expect(links).toHaveCount(3)
  await expect(links.first()).toBeFocused()
  await expect(page.getByRole('button', { name: 'Previous', exact: true })).toBeInViewport()
  await page.keyboard.press('j')
  await expect(links.nth(1)).toBeFocused()
  await page.keyboard.press('Enter')
  await page.getByRole('link', { name: 'Back to items' }).click()
  await expect(links.nth(1)).toBeFocused()
  await page.keyboard.press('j')
  await expect(links.last()).toBeFocused()
  await page.evaluate(() => {
    document.documentElement.style.fontSize = '200%'
    document.body.style.fontSize = '0.875rem'
  })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  await page.getByRole('button', { name: 'Previous', exact: true }).click()
  await expect(links.first()).toBeFocused()
  await expect(links.first()).toBeInViewport()
})
