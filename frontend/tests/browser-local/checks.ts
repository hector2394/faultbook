import { readFile } from 'node:fs/promises'
import process from 'node:process'
import { expect, type BrowserContext, type Page } from '@playwright/test'

export async function restrictToLocal(
  context: BrowserContext,
  origin: string,
  externalRequests: string[],
) {
  await context.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin === origin) return route.continue()
    externalRequests.push(url.origin)
    return route.abort()
  })
}

export async function unlock(page: Page) {
  const accessFile = process.env.FAULTBOOK_TEST_ACCESS_FILE
  if (!accessFile) throw new Error('Missing local browser access handoff')
  await openAccess(page, await readFile(accessFile, 'utf8'))
}

export async function openAccess(page: Page, fragment: string) {
  try {
    await page.goto('/' + fragment)
  } catch {
    throw new Error('Could not open the local workspace')
  }
  await expect.poll(() => page.evaluate(() => location.hash === '#/items')).toBe(true)
}
