import { expect, type Page } from '@playwright/test'
import { openAccess, restrictToLocal } from './checks'
import { test } from './recovery-service'

const sharedInput = 'Synthetic input shared by the development and reserved runs'
const publicAnswer = 'Synthetic development answer'
const restrictedAnswer = 'restricted_answer_not_for_preview'
const restrictedId = 'restricted_execution_not_for_preview'
const restrictedKey = 'restricted_raw_key_not_for_preview'
const restrictedValue = 'restricted_raw_value_not_for_preview'
const reservedContent = [
  sharedInput,
  restrictedAnswer,
  restrictedId,
  restrictedKey,
  restrictedValue,
]

function jsonl(row: Record<string, string>) {
  return Buffer.from(JSON.stringify(row) + '\n')
}

const development = jsonl({ input: sharedInput, result: publicAnswer, run: 'development-run' })
const challenge = jsonl({
  input: 'Unrelated synthetic challenge',
  result: 'Challenge answer',
  run: 'challenge-run',
})
const reserved = jsonl({
  input: sharedInput,
  result: restrictedAnswer,
  run: restrictedId,
  [restrictedKey]: restrictedValue,
})

async function stage(page: Page, source: string, file: Buffer) {
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: 'sampling.jsonl',
    mimeType: 'application/x-ndjson',
    buffer: file,
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill(source)
  const started = page.waitForRequest(
    (request) => request.method() === 'POST' && new URL(request.url()).pathname === '/api/imports',
  )
  const staged = page.waitForResponse(
    (response) =>
      response.request().method() === 'PUT' && /\/api\/imports\/[^/]+\/file$/.test(response.url()),
  )
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Map JSONL fields', exact: true })).toBeVisible()
  return { request: (await started).postDataJSON(), preview: await (await staged).json() }
}

async function validate(page: Page) {
  await page
    .getByRole('textbox', { name: /^Synthetic JSON template/ })
    .fill('{"input":"Fictional input","result":"Fictional answer","run":"fictional-id"}')
  await page.getByLabel('Input', { exact: true }).fill('/input')
  await page.getByLabel('Actual response', { exact: true }).fill('/result')
  await page.getByLabel('Execution ID', { exact: true }).fill('/run')
  await page.getByLabel('Confirm actual response', { exact: true }).check()
  await page.getByRole('button', { name: 'Validate full file', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled()
}

async function confirm(page: Page) {
  const committed = page.waitForResponse(
    (response) =>
      response.request().method() === 'POST' &&
      /\/api\/imports\/[^/]+\/confirm$/.test(response.url()),
  )
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Import complete', exact: true })).toBeVisible()
  return (await committed).json()
}

async function nextImport(page: Page) {
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  await page.getByRole('button', { name: 'Import another file', exact: true }).click()
}

async function linksToItems(page: Page, expected: number) {
  const links = page.locator('main a[href^="#/items/"]')
  await expect(page.getByRole('heading', { name: 'Items', exact: true })).toBeVisible()
  await expect(links).toHaveCount(expected)
  return links.evaluateAll((items) => items.map((item) => item.getAttribute('href') ?? ''))
}

function recordImportReplies(page: Page, origin: string) {
  const replies: Promise<string>[] = []
  page.on('response', (response) => {
    const url = new URL(response.url())
    if (url.origin === origin && /^\/api\/imports(?:\/|$)/.test(url.pathname)) {
      replies.push(response.text())
    }
  })
  return replies
}

test('reserving a linked run hides its old development link and keeps unrelated challenge evidence', async ({
  browser,
  recovery,
}) => {
  const externalRequests: string[] = []
  const context = await browser.newContext({ baseURL: recovery.origin, serviceWorkers: 'block' })
  try {
    await restrictToLocal(context, recovery.origin, externalRequests)
    const page = await context.newPage()
    await openAccess(page, recovery.access())
    await page.getByRole('link', { name: 'Import', exact: true }).click()
    const role = page.getByRole('combobox', { name: 'Sampling role', exact: true })
    await expect(role.locator('option:checked')).toHaveText('Development')
    await expect(role.locator('option')).toHaveText([
      'Development',
      'Challenge cases',
      'Reserved test',
      'Reserved audit',
    ])
    const initial = await stage(page, 'sampling-meter', development)
    expect(initial.preview).toMatchObject({ split: 'development', rows: 1 })
    await validate(page)
    await confirm(page)
    await page.getByRole('link', { name: 'View items', exact: true }).click()
    const [oldLink] = await linksToItems(page, 1)
    if (!oldLink) throw new Error('Missing development link')
    await page.locator('main a[href^="#/items/"]').click()
    await expect(page.getByRole('region', { name: 'Actual response' })).toContainText(publicAnswer)

    await nextImport(page)
    await role.selectOption({ label: 'Challenge cases' })
    const sampled = await stage(page, 'challenge-meter', challenge)
    expect(sampled.request).toMatchObject({ selection: { method: 'challenge' } })
    expect(sampled.preview).toMatchObject({ split: 'development', rows: 1 })
    await validate(page)
    await confirm(page)
    await page.getByRole('link', { name: 'View items', exact: true }).click()
    const before = await linksToItems(page, 2)
    const challengeLink = before.find((link) => link !== oldLink)
    if (!challengeLink) throw new Error('Missing unrelated challenge link')

    const observer = await context.newPage()
    await openAccess(observer, recovery.access())
    expect(await linksToItems(observer, 2)).toEqual(before)
    await nextImport(page)
    await role.selectOption({ label: 'Reserved audit' })
    const replies = recordImportReplies(page, recovery.origin)
    const candidate = await stage(page, 'sampling-meter', reserved)
    expect(candidate.preview).toMatchObject({ split: 'audit', rows: 1 })
    expect(candidate.preview.saved_mapping ?? null).toBeNull()
    await expect(page.getByRole('button', { name: 'Use saved mapping', exact: true })).toHaveCount(
      0,
    )
    await expect(page.getByLabel('Execution file', { exact: true })).toHaveCount(0)
    await validate(page)
    await expect(
      page.getByText('Full file checked: 1 row. Nothing has been saved yet.', { exact: true }),
    ).toBeVisible()
    for (const marker of reservedContent)
      await expect(page.locator('main')).not.toContainText(marker)
    await observer.reload()
    expect(await linksToItems(observer, 2)).toEqual(before)

    const result = await confirm(page)
    expect(result.split).toBe('audit')
    expect(result.summary).toEqual({
      new: 0,
      unchanged: 0,
      enriched: 0,
      conflicting: 0,
      unresolved: 0,
      restricted: 1,
      replay: false,
    })
    await expect(
      page
        .getByText('Restricted executions', { exact: true })
        .locator('..')
        .getByText('1', { exact: true }),
    ).toBeVisible()
    await expect(page.locator('main dt')).toHaveText(['Restricted executions'])
    await expect(page.getByRole('link', { name: 'View items', exact: true })).toHaveCount(0)
    await expect(page.locator('main a[href^="#/items/"]')).toHaveCount(0)
    const wire = (await Promise.all(replies)).join('\n')
    expect(wire).not.toContain('/api/items/')
    expect(wire).not.toContain('#/items/')
    for (const marker of reservedContent) {
      expect(wire).not.toContain(marker)
      await expect(page.locator('main')).not.toContainText(marker)
    }

    await observer.reload()
    expect(await linksToItems(observer, 1)).toEqual([challengeLink])
    let denied: { status: number; body: unknown } | undefined
    await observer.route(
      (url) => url.origin === recovery.origin && /^\/api\/items\/[^/]+$/.test(url.pathname),
      async (route) => {
        // Read the real 404 before Chromium can discard its body during navigation.
        const response = await route.fetch({ maxRedirects: 0 })
        denied = { status: response.status(), body: await response.json() }
        await route.fulfill({ response })
      },
      { times: 1 },
    )
    await observer.goto('/' + oldLink)
    await expect(
      observer.getByRole('heading', { name: 'Example unavailable', exact: true }),
    ).toBeVisible()
    expect(denied).toEqual({ status: 404, body: { detail: 'item_unavailable' } })
    await expect(observer.locator('main')).not.toContainText(publicAnswer)
    expect(externalRequests).toEqual([])
  } finally {
    await context.close()
  }
})
