import { truncate, writeFile } from 'node:fs/promises'
import { expect, test, type Page } from '@playwright/test'
import { restrictToLocal, unlock } from './checks'
import { holdNext } from './evidence-fixtures'

const producerId = '90071992547409931234'
const input = 'What did the meter record?'
const filename = 'lectura ñ.jsonl'

const template =
  '{"input":"example","result":{"text":false,"alternate":true},"expected":"reference","run_id":1}'
const execution = `{"input":"${input}","result":{"text":false,"alternate":true},"expected":"false","run_id":${producerId}}\n`

async function checkJsonlFile(page: Page, source: string) {
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: filename,
    mimeType: 'application/x-ndjson',
    buffer: Buffer.from(execution),
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill(source)
  const templateBox = page.getByRole('textbox', { name: /^Synthetic JSON template/ })
  await expect(templateBox).toHaveCount(0)
  const upload = page.waitForRequest(
    (request) => request.method() === 'PUT' && /\/api\/imports\/[^/]+\/file$/.test(request.url()),
  )
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  expect((await (await upload).headerValue('x-filename')) ?? '').toBe(encodeURIComponent(filename))
  await expect(templateBox).toBeVisible()
}

async function mapExecution(page: Page) {
  await page.getByRole('textbox', { name: /^Synthetic JSON template/ }).fill(template)
  await page.getByLabel('Input', { exact: true }).fill('/input')
  await page.getByLabel('Actual response', { exact: true }).fill('/result/text')
  await page.getByLabel('Reference', { exact: true }).fill('/expected')
  await page.getByLabel('Execution ID', { exact: true }).fill('/run_id')
  await page.getByLabel('Confirm actual response', { exact: true }).check()
}

test('an oversized file can be replaced without starting an import', async ({
  page,
  baseURL,
}, testInfo) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  const file = testInfo.outputPath('oversized.jsonl')
  await writeFile(file, '', { flag: 'wx' })
  await truncate(file, 125 * 1024 * 1024 + 1)
  let started = false
  await page.route('**/api/imports', (route) => {
    started = true
    return route.abort()
  })
  await page.getByLabel('Execution file', { exact: true }).setInputFiles(file)
  const source = page.getByRole('textbox', { name: /^Source/ })
  await source.fill('readings')
  await page.getByRole('button', { name: 'Check file format' }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toBeFocused()
  expect(started).toBe(false)
  await expect(alert).toContainText('125 MiB')
  await expect(source).toHaveValue('readings')
  await page.unroute('**/api/imports')
  await checkJsonlFile(page, 'readings')
  await expect(alert).toBeHidden()
  await page.getByRole('button', { name: 'Cancel import' }).click()
  expect(externalRequests).toEqual([])
})

test('a blank source keeps the error in focus until corrected', async ({ page, baseURL }) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: filename,
    mimeType: 'application/x-ndjson',
    buffer: Buffer.from(execution),
  })
  const field = page.getByRole('textbox', { name: /^Source/ })
  await field.fill('   ')
  const error = page.getByRole('alert')
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.getByRole('button', { name: 'Check file format' }).click()
    await expect(error).toContainText('enter its source')
    await expect(error).toBeFocused()
  }
  await field.fill('readings')
  await expect(error).toBeHidden()
  expect(externalRequests).toEqual([])
})

test('changing source or mapping requires confirming the actual response again', async ({
  page,
  baseURL,
}) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.setViewportSize({ width: 320, height: 480 })
  await checkJsonlFile(page, 'meter')
  const mapping = page.getByRole('heading', { name: 'Map JSONL fields' })
  await expect(mapping).toBeFocused()
  await expect(mapping).toBeInViewport()
  await mapExecution(page)
  const confirmation = page.getByLabel('Confirm actual response', { exact: true })
  await expect(confirmation).toBeChecked()
  const example = page.getByRole('textbox', { name: /^Synthetic JSON template/ })
  await example.fill('{')
  await confirmation.check()
  const alert = page.getByRole('alert')
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.getByRole('button', { name: 'Validate full file' }).click()
    await expect(alert).toContainText('Enter a valid synthetic JSON object')
    await expect(alert).toBeFocused()
    await expect(alert).toBeInViewport()
  }
  await example.fill(template)
  await expect(alert).toBeHidden()
  await expect(confirmation).not.toBeChecked()
  await expect(page.getByRole('textbox', { name: /^Source/ })).toBeDisabled()
  await page.getByRole('button', { name: 'Cancel import', exact: true }).click()
  await expect(page.getByLabel('Execution file', { exact: true })).toBeInViewport()
  await checkJsonlFile(page, 'second-meter')
  await expect(confirmation).not.toBeChecked()
  await mapExecution(page)
  await page.getByLabel('Actual response', { exact: true }).fill('/result/alternate')
  await expect(confirmation).not.toBeChecked()
  await page.getByLabel('Input', { exact: true }).fill('/unknown')
  await page
    .getByRole('textbox', { name: /^Synthetic JSON template/ })
    .fill(JSON.stringify({ ...JSON.parse(template), unknown: 'example' }))
  await confirmation.check()
  const release = await holdNext(page, '**/api/imports/*/mapping')
  const validate = page.getByRole('button', { name: 'Validate full file' })
  await validate.evaluate((button) => button.scrollIntoView({ block: 'end' }))
  await validate.click()
  try {
    await expect(page.getByText('Checking the full file…')).toBeInViewport({ ratio: 1 })
  } finally {
    release()
  }
  await expect(page.getByRole('alert')).toContainText('Line 1 · missing input /unknown')
  await expect(page.getByRole('alert')).toBeFocused()
  await expect(page.getByRole('alert')).toBeInViewport()
  expect(externalRequests).toEqual([])
})

async function expectMappingRestart(page: Page) {
  await expect(page.getByText(/previously validated mapping cannot be verified/i)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toHaveCount(0)
  await expect(page.getByRole('textbox', { name: /^Synthetic JSON template/ })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Cancel import', exact: true })).toBeEnabled()
}

test('a different or restored view cannot confirm a previously validated JSONL mapping', async ({
  page,
  baseURL,
}) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await checkJsonlFile(page, 'mapping-recovery')

  // An ordinary duplicate window inherits the opener's draft before either one validates.
  const popup = page.waitForEvent('popup')
  await page.evaluate(() => {
    window.open(location.href, '_blank')
  })
  const competing = await popup
  try {
    await page.bringToFront()
    await mapExecution(page)
    await competing.bringToFront()
    await mapExecution(competing)
    await competing.getByLabel('Actual response', { exact: true }).fill('/result/alternate')
    await competing.getByLabel('Confirm actual response', { exact: true }).check()

    await page.bringToFront()
    await page.getByRole('button', { name: 'Validate full file' }).click()
    await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled()

    await competing.bringToFront()
    const conflicted = competing.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        /\/api\/imports\/[^/]+\/mapping$/.test(response.url()) &&
        response.status() === 409,
    )
    await competing.getByRole('button', { name: 'Validate full file' }).click()
    await conflicted
    await expectMappingRestart(competing)

    await page.bringToFront()
    await page.reload()
    await expectMappingRestart(page)
    await page.getByRole('button', { name: 'Cancel import', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Check file format', exact: true })).toBeEnabled()
    await page.getByRole('link', { name: 'Items', exact: true }).click()
    await expect(page.getByText('No executions yet', { exact: true })).toBeVisible()
    expect(externalRequests).toEqual([])
  } finally {
    await competing.close()
  }
})

test('confirmed JSONL survives a lost receipt and opens the exact evidence and types', async ({
  page,
  browser,
  baseURL,
}) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await checkJsonlFile(page, 'meter')
  await mapExecution(page)
  await page.setViewportSize({ width: 320, height: 480 })
  await page.getByRole('button', { name: 'Validate full file' }).click()
  const confirmation = page.getByRole('button', { name: 'Confirm import', exact: true })
  await expect(confirmation).toBeEnabled()
  await expect(page.getByText(/Full file checked/)).toBeInViewport()
  await expect(confirmation).toBeInViewport()

  const freshContext = await browser.newContext({ baseURL, serviceWorkers: 'block' })
  try {
    await restrictToLocal(freshContext, baseURL, externalRequests)
    const fresh = await freshContext.newPage()
    await unlock(fresh)
    await expect(fresh.getByText('No executions yet', { exact: true })).toBeVisible()

    let commitStatus: number | undefined
    // Keep interception active while the browser requests the missing receipt.
    await page.context().route(
      (url) => url.origin === baseURL && /^\/api\/imports\/[^/]+\/confirm$/.test(url.pathname),
      async (route) => {
        commitStatus = (await route.fetch({ maxRedirects: 0 })).status()
        await route.abort()
      },
      { times: 1 },
    )
    const reconcile = page.waitForResponse(
      (response) =>
        response.request().method() === 'GET' && /\/api\/imports\/[^/]+$/.test(response.url()),
    )
    await confirmation.click()
    expect((await reconcile).ok()).toBe(true)
    expect(commitStatus).toBe(200)
    await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Import complete' })).toBeInViewport()
    await expect(page.getByRole('link', { name: 'View items' })).toBeVisible()
    await fresh.reload()
    const executions = fresh.locator('main a[href^="#/items/"]')
    await expect(executions).toHaveCount(1)
    const scopedLink = /^#\/items\/([0-9a-f]{32})\/([^/]+)$/
    await expect(executions).toHaveAttribute('href', scopedLink)
    const link = (await executions.getAttribute('href'))?.match(scopedLink)
    const project = link?.[1]
    const id = link?.[2]
    if (!project || !id) throw new Error('Missing project-scoped execution link')
    await executions.click()
    await fresh.reload()

    await expect(fresh.getByText(producerId, { exact: true })).toBeVisible()
    await expect(fresh.getByText(input, { exact: true })).toBeVisible()
    const actual = fresh.getByRole('region', { name: 'Actual response' })
    const reference = fresh.getByRole('region', { name: 'Reference' })
    await expect(actual).toContainText('false')
    await expect(actual.getByText(/^boolean$/i)).toBeVisible()
    await expect(reference).toContainText('false')
    await expect(reference.getByText(/^string$/i)).toBeVisible()
    const differentProject = (project[0] === 'a' ? 'b' : 'a') + project.slice(1)
    await fresh.goto('/#/items/' + differentProject + '/' + id)
    await expect(fresh.getByRole('heading', { name: 'Example unavailable' })).toBeVisible()
    await expect(fresh.getByText(producerId, { exact: true })).toHaveCount(0)
    expect(externalRequests).toEqual([])
  } finally {
    await freshContext.close()
  }
})
