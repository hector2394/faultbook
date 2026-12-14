import { expect, test, type Page } from '@playwright/test'
import { restrictToLocal, unlock } from './checks'

const file = Buffer.from(
  JSON.stringify({
    resourceSpans: [
      {
        scopeSpans: [
          { spans: [{ traceId: 'aa'.repeat(16), spanId: 'aa'.repeat(8), name: 'synthetic' }] },
        ],
      },
    ],
  }),
)

function deferred<T>() {
  let finish!: (value: T) => void
  const ready = new Promise<T>((resolve) => {
    finish = resolve
  })
  return { finish, ready }
}

async function start(page: Page, source: string) {
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: source + '.jsonl',
    mimeType: 'application/x-ndjson',
    buffer: file,
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill(source)
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
}

async function observeParsedReply(page: Page, job: string) {
  await page.evaluate((id) => {
    const parse = Response.prototype.json
    Response.prototype.json = function () {
      return parse.call(this).then((value: unknown) => {
        if (value && typeof value === 'object' && 'id' in value && value.id === id) {
          Response.prototype.json = parse
          // Run after the app's callbacks from this actual response body have settled.
          requestAnimationFrame(() => {
            document.documentElement.dataset.lateReplyParsed = 'yes'
          })
        }
        return value
      })
    }
  }, job)
}

test('a late start reply cannot replace the newer draft after navigation', async ({
  page,
  baseURL,
}) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  await page.getByRole('link', { name: 'Import', exact: true }).click()

  const accepted = deferred<string>()
  const release = deferred<void>()
  await page.route(
    (url) => url.origin === baseURL && url.pathname === '/api/imports',
    async (route) => {
      const response = await route.fetch({ maxRedirects: 0 })
      const receipt: { id: string } = await response.json()
      accepted.finish(receipt.id)
      await release.ready
      await route.fulfill({ response })
    },
    { times: 1 },
  )
  try {
    await start(page, 'late-old')
    const old = await accepted.ready
    let staleUpload = false
    await page.route(
      (url) => url.origin === baseURL && url.pathname === '/api/imports/' + old + '/file',
      async (route) => {
        staleUpload = true
        await route.abort()
      },
    )
    await page.getByRole('link', { name: 'Items', exact: true }).click()
    await page.getByRole('link', { name: 'Import', exact: true }).click()

    const later = page.waitForResponse(
      (response) =>
        response.request().method() === 'POST' &&
        new URL(response.url()).pathname === '/api/imports' &&
        response.status() === 201,
    )
    await start(page, 'late-current')
    const current: { id: string } = await (await later).json()
    expect(current.id).not.toBe(old)
    await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled()
    await observeParsedReply(page, old)
    release.finish()
    await expect(page.locator('html')).toHaveAttribute('data-late-reply-parsed', 'yes')

    const restored = page.waitForResponse(
      (response) =>
        response.request().method() === 'GET' &&
        /^\/api\/imports\/[^/]+$/.test(new URL(response.url()).pathname) &&
        response.ok(),
    )
    await page.reload()
    expect(new URL((await restored).url()).pathname).toBe('/api/imports/' + current.id)
    expect(staleUpload).toBe(false)
    await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled()
    await page.getByRole('button', { name: 'Cancel import', exact: true }).click()
    expect(externalRequests).toEqual([])
  } finally {
    release.finish()
  }
})
