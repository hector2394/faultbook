import { expect, type Locator, type Page } from '@playwright/test'
import { openAccess, restrictToLocal } from './checks'
import { test as base } from './recovery-service'

type Workspace = {
  page: Page
  openTab: () => Promise<Page>
}

export const test = base.extend<{ workspace: Workspace }>({
  workspace: async ({ browser, recovery }, use) => {
    const externalRequests: string[] = []
    const context = await browser.newContext({ baseURL: recovery.origin, serviceWorkers: 'block' })
    try {
      await restrictToLocal(context, recovery.origin, externalRequests)
      async function openTab() {
        const page = await context.newPage()
        await openAccess(page, recovery.access())
        return page
      }
      await use({ page: await openTab(), openTab })
      expect(externalRequests).toEqual([])
    } finally {
      await context.close()
    }
  },
})

export async function holdNext(page: Page, path: string) {
  let release!: () => void
  const held = new Promise<void>((resolve) => {
    release = resolve
  })
  await page.route(
    path,
    async (route) => {
      await held
      await route.continue()
    },
    { times: 1 },
  )
  return release
}

type Row = {
  input: string
  result?: string
  reference?: string
  run?: string
  input_id?: string
  error?: string
  calls?: string[]
}
const template = '{"input":"example","result":"example","run":"example","input_id":"example"}'

export async function uploadEvidence(
  page: Page,
  filename: string,
  rows: Row | Row[],
  role: 'Development' | 'Reserved test' | 'Reserved audit' = 'Development',
) {
  const all = [rows].flat()
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  const file = page.getByLabel('Execution file', { exact: true })
  const newFile = page.getByRole('button', { name: 'Import another file', exact: true })
  await expect(file.and(page.locator(':enabled')).or(newFile)).toBeVisible()
  if (await newFile.isVisible()) await newFile.click()
  await page
    .getByRole('combobox', { name: 'Sampling role', exact: true })
    .selectOption({ label: role })
  await page.getByRole('textbox', { name: /^Source/ }).fill('synthetic-meter')
  await file.setInputFiles({
    name: filename,
    mimeType: 'application/x-ndjson',
    buffer: Buffer.from(all.map((row) => JSON.stringify(row) + '\n').join('')),
  })
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  await page.getByRole('textbox', { name: /^Synthetic JSON template/ }).fill(template)
  await page.getByLabel('Input', { exact: true }).fill('/input')
  await page.getByLabel('Actual response', { exact: true }).fill('/result')
  if (all.some((r) => r.reference))
    await page.getByLabel('Reference', { exact: true }).fill('/reference')
  if (all.some((r) => r.error))
    await page.getByLabel('Execution error', { exact: true }).fill('/error')
  if (all.some((r) => r.calls))
    await page.getByLabel('Ordered evidence', { exact: true }).fill('/calls')
  if (all[0]?.run) await page.getByLabel('Execution ID', { exact: true }).fill('/run')
  if (all[0]?.input_id) await page.getByLabel('Input ID', { exact: true }).fill('/input_id')
  await page.getByLabel('Confirm actual response', { exact: true }).check()
  await page.getByRole('button', { name: 'Validate full file', exact: true }).click()
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Import complete', exact: true })).toBeVisible()
}

export async function itemLinks(page: Page, count: number) {
  await page.getByRole('link', { name: 'Items', exact: true }).click()
  const links = page.locator('main a[href^="#/items/"]')
  if (count === 0) await expect(page.getByText('No executions yet', { exact: true })).toBeVisible()
  await expect(links).toHaveCount(count)
  return links.evaluateAll((items) => items.map((item) => item.getAttribute('href') ?? ''))
}

export async function linkTo(locator: Locator) {
  await expect(locator).toBeVisible()
  const href = await locator.getAttribute('href')
  if (!href?.startsWith('#/items/')) throw new Error('Missing local evidence link')
  return href
}

export async function openReview(page: Page) {
  const link = page.getByRole('link', { name: 'Review evidence', exact: true })
  await expect(link).toBeVisible()
  await link.click()
  await expect(page.getByRole('heading', { name: 'Review evidence', exact: true })).toBeVisible()
}

export async function createMode(page: Page, name = 'Units') {
  await page.getByText('Group notes').click()
  await page.getByText('New mode').click()
  for (const [label, value] of Object.entries({
    Name: name,
    Definition: 'Units are missing',
    'Decision rule': 'Require a unit',
    'Pass example': '8 m',
    'Fail example': '8',
  })) {
    await page.getByLabel(label, { exact: true }).fill(value)
  }
  await page.getByText('Save mode').click()
  await expect(page.getByLabel('Target mode').getByRole('option', { name })).toHaveCount(1)
}
