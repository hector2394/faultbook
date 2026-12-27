import { expect, type Page, type Response } from '@playwright/test'
import { openAccess, restrictToLocal } from './checks'
import { test } from './recovery-service'

const fixture = Buffer.from(
  JSON.stringify({
    resourceSpans: [
      {
        scopeSpans: [
          {
            spans: [
              {
                name: 'generate_content recovery',
                traceId: '4a'.repeat(16),
                spanId: '7c'.repeat(8),
                startTimeUnixNano: '10',
                endTimeUnixNano: '20',
              },
            ],
          },
        ],
      },
    ],
  }),
)

async function openImport(page: Page, access: string) {
  await openAccess(page, access)
  await page.getByRole('link', { name: 'Import', exact: true }).click()
}

async function reopenImport(page: Page, access: string) {
  try {
    await Promise.all([
      page.waitForURL((url) => url.hash === '#/items'),
      page.evaluate((fragment) => {
        // The app handles the same-tab handoff and reloads itself.
        requestAnimationFrame(() => {
          location.hash = fragment
        })
      }, access),
    ])
  } catch {
    throw new Error('Could not reopen the local workspace')
  }
  await page.getByRole('link', { name: 'Import', exact: true }).click()
}

async function stage(page: Page) {
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: 'recovery.jsonl',
    mimeType: 'application/x-ndjson',
    buffer: fixture,
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill('recovery')
  const created = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' && new URL(response.url()).pathname === '/api/imports',
  )
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  const receipt: { id?: string } = await (await created).json()
  await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled()
  if (!receipt.id) throw new Error('Missing local import identifier')
  return receipt.id
}

function readReceipt(response: Response, job: string) {
  return (
    response.request().method() === 'GET' &&
    new URL(response.url()).pathname === '/api/imports/' + job
  )
}

async function expectOneItem(page: Page) {
  await page.getByRole('link', { name: 'View items', exact: true }).click()
  await expect(page.locator('main a[href^="#/items/"]')).toHaveCount(1)
}

test('restarts an interrupted draft without saving it or reusing its confirmation', async ({
  browser,
  recovery,
}) => {
  const externalRequests: string[] = []
  const context = await browser.newContext({ baseURL: recovery.origin, serviceWorkers: 'block' })
  try {
    await restrictToLocal(context, recovery.origin, externalRequests)
    const page = await context.newPage()
    await openImport(page, recovery.access())
    const draft = await stage(page)
    await recovery.restart()
    await reopenImport(page, recovery.access())
    await expect(page.getByText('Import interrupted', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toHaveCount(0)

    await page.getByRole('link', { name: 'Items', exact: true }).click()
    await expect(page.getByText('No executions yet', { exact: true })).toBeVisible()
    await page.getByRole('link', { name: 'Import', exact: true }).click()
    await page.getByRole('button', { name: 'Choose file again', exact: true }).click()
    expect(await stage(page)).not.toBe(draft)
    await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
    await expect(page.getByRole('heading', { name: 'Import complete', exact: true })).toBeVisible()
    await expectOneItem(page)
    expect(externalRequests).toEqual([])
  } finally {
    await context.close()
  }
})

test('recovers the exact committed receipt after losing the reply and restarting the service', async ({
  browser,
  recovery,
}) => {
  const externalRequests: string[] = []
  const context = await browser.newContext({ baseURL: recovery.origin, serviceWorkers: 'block' })
  try {
    await restrictToLocal(context, recovery.origin, externalRequests)
    const page = await context.newPage()
    await openImport(page, recovery.access())
    const job = await stage(page)
    let committed: unknown
    // Keep the receipt request out of the one-shot route while it closes.
    await page.route(
      recovery.origin + '/api/imports/' + job + '/confirm',
      async (route) => {
        committed = await (await route.fetch({ maxRedirects: 0 })).json()
        await recovery.restart()
        await route.abort()
      },
      { times: 1 },
    )
    const oldAccess = page.waitForResponse(
      (response) => readReceipt(response, job) && response.status() === 401,
    )
    await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
    await oldAccess
    expect(committed).toMatchObject({
      id: job,
      status: 'complete',
      summary: { new: 1, replay: false },
    })

    let recovered: Promise<unknown> | undefined
    page.on('response', (response) => {
      if (readReceipt(response, job) && response.ok()) recovered = response.json()
    })
    await reopenImport(page, recovery.access())
    await expect(page.getByRole('heading', { name: 'Import complete', exact: true })).toBeVisible()
    expect(await recovered).toEqual(committed)
    await expectOneItem(page)
    expect(externalRequests).toEqual([])
  } finally {
    await context.close()
  }
})
