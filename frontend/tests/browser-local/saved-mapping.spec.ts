import { expect, type Browser, type Page } from '@playwright/test'
import { openAccess, restrictToLocal } from './checks'
import { test } from './recovery-service'

const source = 'saved-meter'
const privateKey = 'staged_nested_field_not_for_preview'
const privateValue = 'staged_payload_not_for_preview'
const template =
  '{"input":{"prompt":"Invented"},"answer":"Response","alternate":"Alternative","reference":"Expected","execution":"id"}'

type MappingReceipt = {
  saved_mapping?: {
    revision: string
    version: number
    compatible: boolean
    new_fields: number
  } | null
}

function jsonl(execution: string, drift = false) {
  const input = {
    prompt: privateValue + execution,
    ...(drift ? { [privateKey]: privateValue } : {}),
  }
  return Buffer.from(
    JSON.stringify({
      input,
      answer: 'Actual',
      alternate: 'Alternative',
      reference: 'Expected',
      execution,
    }) + '\n',
  )
}

async function openImport(browser: Browser, origin: string, access: string, egress: string[]) {
  const context = await browser.newContext({ baseURL: origin, serviceWorkers: 'block' })
  try {
    await restrictToLocal(context, origin, egress)
    const page = await context.newPage()
    await openAccess(page, access)
    await page.getByRole('link', { name: 'Import', exact: true }).click()
    return { page, context }
  } catch (error) {
    await context.close()
    throw error
  }
}

async function stage(page: Page, name: string, buffer: Buffer) {
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: 'saved-mapping.jsonl',
    mimeType: 'application/x-ndjson',
    buffer,
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill(name)
  const staged = page.waitForResponse(
    (response) =>
      response.request().method() === 'PUT' && /\/api\/imports\/[^/]+\/file$/.test(response.url()),
  )
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Map JSONL fields', exact: true })).toBeVisible()
  const receipt: MappingReceipt = await (await staged).json()
  return receipt.saved_mapping
}

async function seedMapping(page: Page) {
  await stage(page, source, jsonl('seed'))
  await validateManually(page)
  await save(page)
}

async function validateManually(page: Page, responsePath = '/answer') {
  await page.getByRole('textbox', { name: /^Synthetic JSON template/ }).fill(template)
  for (const [label, path] of [
    ['Input', '/input'],
    ['Actual response', responsePath],
    ['Reference', '/reference'],
    ['Execution ID', '/execution'],
  ] as const) {
    await page.getByLabel(label, { exact: true }).fill(path)
  }
  await page.getByLabel('Confirm actual response', { exact: true }).check()
  await page.getByRole('button', { name: 'Validate full file', exact: true }).click()
}

async function save(page: Page) {
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Import complete', exact: true })).toBeVisible()
}

function recordImportReplies(page: Page, origin: string) {
  const replies: Promise<string>[] = []
  page.on('response', (response) => {
    const url = new URL(response.url())
    if (url.origin === origin && /^\/api\/imports(?:\/|$)/.test(url.pathname)) {
      // WebKit exposes no body for a successful cancellation.
      if (response.status() === 204) {
        expect(response.request().method()).toBe('DELETE')
        expect(response.headers()['content-length'] ?? '0').toBe('0')
        expect(response.headers()['transfer-encoding']).toBeUndefined()
        return
      }
      replies.push(response.text())
    }
  })
  return replies
}

test('restarts with an opt-in source mapping but does not silently reuse it after drift', async ({
  browser,
  recovery,
}) => {
  const externalRequests: string[] = []
  const initial = await openImport(browser, recovery.origin, recovery.access(), externalRequests)
  try {
    await seedMapping(initial.page)
  } finally {
    await initial.context.close()
  }
  await recovery.restart()

  const fresh = await openImport(browser, recovery.origin, recovery.access(), externalRequests)
  const { page } = fresh
  try {
    const replies = recordImportReplies(page, recovery.origin)
    const useSaved = page.getByRole('button', { name: 'Use saved mapping', exact: true })
    const cancelDraft = page.getByRole('button', { name: 'Cancel import', exact: true })
    const ready = page.getByRole('button', { name: 'Confirm import', exact: true })
    const responseConsent = page.getByLabel('Confirm actual response', { exact: true })
    const reused = jsonl('reuse')

    expect((await stage(page, 'different-meter', reused)) ?? null).toBeNull()
    await expect(useSaved).toHaveCount(0)
    await expect(page.getByLabel('Actual response', { exact: true })).toHaveValue('')
    await cancelDraft.click()

    await page.setViewportSize({ width: 320, height: 480 })
    const offered = await stage(page, source, reused)
    await expect(page.getByText('Saved mapping, version 1', { exact: true })).toBeVisible()
    expect(offered).toMatchObject({ version: 1, compatible: true })
    if (!offered?.revision) throw new Error('Missing local source mapping revision')
    const responseField = page.getByLabel('Actual response', { exact: true })
    await expect(responseField).toHaveValue('')
    await responseField.focus()
    const refresh = await page.waitForResponse(
      (response) =>
        response.request().method() === 'GET' && /\/api\/imports\/[^/]+$/.test(response.url()),
    )
    expect(refresh.ok()).toBe(true)
    await expect(responseField).toBeFocused()
    await useSaved.click()
    await expect(page.getByRole('heading', { name: 'Review saved JSONL mapping' })).toBeFocused()
    await expect(page.getByRole('heading', { name: 'Review saved JSONL mapping' })).toBeInViewport()
    await expect(page.getByText('/answer', { exact: true })).toBeVisible()
    await expect(responseConsent).not.toBeChecked()
    const validate = page.getByRole('button', { name: 'Validate full file', exact: true })
    await expect(validate).toBeDisabled()
    await expect(ready).toHaveCount(0)
    await expect(page.getByText(/does not authorize sharing or exporting data/i)).toBeVisible()
    await page.setViewportSize({ width: 320, height: 480 })
    await responseConsent.check()
    await page.getByRole('button', { name: 'Use a new mapping' }).click()
    const manual = page.getByRole('heading', { name: 'Map JSONL fields' })
    await expect(manual).toBeFocused()
    await expect(manual).toBeInViewport()
    await expect(responseField).toHaveValue('')
    await expect(responseConsent).not.toBeChecked()
    await useSaved.click()
    await expect(responseConsent).not.toBeChecked()
    await responseConsent.check()
    const validation = page.waitForRequest(
      (request) =>
        request.method() === 'POST' && /\/api\/imports\/[^/]+\/mapping$/.test(request.url()),
    )
    await validate.click()
    expect((await validation).postDataJSON()).toEqual({
      saved_revision: offered.revision,
      response_confirmed: true,
    })
    await save(page)

    await page.getByRole('button', { name: 'Import another file', exact: true }).click()
    const drift = await stage(page, source, jsonl('changed', true))
    expect(drift).toMatchObject({ compatible: false, new_fields: 1 })
    await expect(
      page.getByText('The saved mapping is not compatible with this file. Create a new mapping.'),
    ).toBeVisible()
    await expect(page.getByText(/^New field occurrences: 1\./)).toBeVisible()
    await expect(useSaved).toHaveCount(0)
    await expect(ready).toHaveCount(0)
    await expect(page.getByLabel('Actual response', { exact: true })).toHaveValue('')
    await expect(page.locator('main')).not.toContainText(privateValue)
    await expect(page.locator('main')).not.toContainText(privateKey)
    const responses = (await Promise.all(replies)).join('\n')
    expect(responses).not.toContain(privateValue)
    expect(responses).not.toContain(privateKey)

    await cancelDraft.click()
    await page.getByRole('link', { name: 'Items', exact: true }).click()
    await expect(page.locator('main a[href^="#/items/"]')).toHaveCount(2)
    expect(externalRequests).toEqual([])
  } finally {
    await fresh.context.close()
  }
})

test('a valid incomplete mapping imports without replacing the prior reusable mapping', async ({
  browser,
  recovery,
}) => {
  const externalRequests: string[] = []
  const initial = await openImport(browser, recovery.origin, recovery.access(), externalRequests)
  let originalRevision: string
  try {
    const { page } = initial
    await seedMapping(page)
    const replies = recordImportReplies(page, recovery.origin)
    await page.getByRole('button', { name: 'Import another file', exact: true }).click()
    const previous = await stage(page, source, jsonl('not-reusable', true))
    expect(previous).toMatchObject({
      version: 1,
      compatible: false,
      paths: { response: '/answer' },
    })
    if (!previous?.revision) throw new Error('Missing prior reusable mapping')
    originalRevision = previous.revision

    await validateManually(page, '/alternate')
    const completed = page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        /\/api\/imports\/[^/]+\/confirm$/.test(response.url()),
    )
    await save(page)
    await expect(
      page.getByText('Mapping not saved for reuse: the file structure differs from this mapping.'),
    ).toBeVisible()
    expect(await (await completed).json()).toMatchObject({
      status: 'complete',
      summary: { new: 1, replay: false },
      mapping_reuse_unavailable: 'template_shape_incomplete',
    })
    await expect(page.locator('main')).not.toContainText(privateValue)
    await expect(page.locator('main')).not.toContainText(privateKey)
    const responses = (await Promise.all(replies)).join('\n')
    expect(responses).not.toContain(privateValue)
    expect(responses).not.toContain(privateKey)
  } finally {
    await initial.context.close()
  }

  await recovery.restart()
  const fresh = await openImport(browser, recovery.origin, recovery.access(), externalRequests)
  try {
    const { page } = fresh
    const saved = await stage(page, source, jsonl('check-previous'))
    expect(saved).toMatchObject({
      revision: originalRevision,
      version: 1,
      compatible: true,
      paths: { response: '/answer' },
    })
    await expect(page.getByText('Saved mapping, version 1', { exact: true })).toBeVisible()
    await expect(page.getByRole('button', { name: 'Use saved mapping', exact: true })).toBeEnabled()
    await page.getByRole('button', { name: 'Cancel import', exact: true }).click()
    await page.getByRole('link', { name: 'Items', exact: true }).click()
    await expect(page.locator('main a[href^="#/items/"]')).toHaveCount(2)
    expect(externalRequests).toEqual([])
  } finally {
    await fresh.context.close()
  }
})

test('withdraws an open saved mapping after a reservation in a second tab', async ({
  browser,
  recovery,
}) => {
  const requests: string[] = []
  const pending = await openImport(browser, recovery.origin, recovery.access(), requests)
  const audit = await openImport(browser, recovery.origin, recovery.access(), requests)
  try {
    await seedMapping(pending.page)
    await pending.page.getByRole('button', { name: 'Import another file' }).click()
    await stage(pending.page, source, jsonl('pending'))
    await pending.page.getByRole('button', { name: 'Use saved mapping' }).click()
    const saved = pending.page.getByText('/answer', { exact: true })
    await expect(saved).toBeVisible()
    await audit.page.getByLabel('Sampling role').selectOption({ label: 'Reserved audit' })
    await stage(audit.page, source, jsonl('seed'))
    await validateManually(audit.page)
    await save(audit.page)
    await pending.page.bringToFront()
    await expect(saved).toHaveCount(0)
    await expect(pending.page.getByRole('button', { name: 'Use saved mapping' })).toHaveCount(0)
    await expect(pending.page.getByLabel('Synthetic JSON template')).toBeVisible()
    expect(requests).toEqual([])
  } finally {
    await audit.context.close()
    await pending.context.close()
  }
})

test('a repeated execution is visible before confirmation and on the receipt', async ({
  browser,
  recovery,
}) => {
  const requests: string[] = []
  const { page, context } = await openImport(browser, recovery.origin, recovery.access(), requests)
  try {
    const rows = Array.from({ length: 20 }, (_, i) => jsonl(String(i + 1)))
    rows[6] = rows[11]!
    await stage(page, source, Buffer.concat(rows))
    await validateManually(page)
    const warning = page.getByText('Line 12 repeats line 7.')
    await expect(warning).toBeVisible()
    await expect(page.getByText(/19 unique executions/)).toBeVisible()
    await expect(page.getByText('1 duplicate row.')).toBeVisible()
    await expect(page.getByText(/Check the original file/)).toBeVisible()
    await save(page)
    await expect(warning).toBeVisible()
    await expect(page.getByText(/20 rows, 19 unique executions/)).toBeVisible()
    await expect(page.getByText(privateValue, { exact: false })).toHaveCount(0)
    expect(requests).toEqual([])
  } finally {
    await context.close()
  }
})

test('an unverified import hides duplicate lines until a fresh receipt arrives', async ({
  browser,
  recovery,
}) => {
  const requests: string[] = []
  const { page, context } = await openImport(browser, recovery.origin, recovery.access(), requests)
  try {
    await stage(page, source, Buffer.concat([jsonl('same'), jsonl('same')]))
    await validateManually(page)
    const warning = page.getByText('Line 2 repeats line 1.')
    const status = page.getByRole('button', { name: 'Check import status' })
    const confirm = page.getByRole('button', { name: 'Confirm import' })
    await expect(warning).toBeVisible()

    let loseStatus = false
    await page.route(/\/api\/imports\/[^/]+$/, (route) => {
      if (route.request().method() === 'DELETE') return route.abort()
      if (!loseStatus) return route.fallback()
      loseStatus = false
      return route.abort()
    })
    await page.getByRole('button', { name: 'Cancel import' }).click()
    await expect(status).toBeEnabled()
    await expect.soft(warning).toHaveCount(0, { timeout: 1000 })
    await status.click()
    await expect(warning).toBeVisible()

    await page.route(
      '**/api/imports/*/confirm',
      (route) => {
        loseStatus = true
        return route.abort()
      },
      { times: 1 },
    )
    await confirm.click()
    await expect(status).toBeEnabled()
    await expect.soft(warning).toHaveCount(0, { timeout: 1000 })
    await status.click()
    await expect(warning).toBeVisible()

    await page.route('**/api/imports/*/confirm', (route) =>
      route.fulfill({ status: 409, json: { detail: 'saved_mapping_stale' } }),
    )
    await confirm.click()
    await expect(page.getByText(/source mapping changed/i)).toBeVisible()
    await expect(warning).toHaveCount(0)
    await expect(page.getByText(/unique execution/)).toHaveCount(0)
    expect(requests).toEqual([])
  } finally {
    await context.close()
  }
})
