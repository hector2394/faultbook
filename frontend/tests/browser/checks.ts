import AxeBuilder from '@axe-core/playwright'
import { expect, test as base, type Page } from '@playwright/test'

export { expect }
export const test = base.extend({
  page: async ({ page, baseURL }, use) => {
    if (!baseURL) throw new Error('Missing fixture site URL')
    const site = new URL(baseURL)
    const assets = site.pathname + 'assets/'
    const unexpected: string[] = []
    page.on('pageerror', (error) => unexpected.push(error.message))
    page.on('console', (message) => {
      if (message.type() === 'error') unexpected.push(message.text())
    })
    await page.route('**/*', (route) => {
      const request = route.request()
      const url = new URL(request.url())
      if (
        url.origin === site.origin &&
        request.method() === 'GET' &&
        (url.pathname === site.pathname || url.pathname.startsWith(assets))
      )
        return route.continue()
      unexpected.push(`${request.method()} ${url.origin}${url.pathname}`)
      return route.abort()
    })
    await use(page)
    expect(unexpected).toEqual([])
  },
})

export async function checkLayout(page: Page) {
  await page.evaluate(() => document.fonts.ready)
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - window.innerWidth,
  )
  expect(overflow).toBeLessThanOrEqual(0)
  const { violations } = await new AxeBuilder({ page }).analyze()
  expect(
    violations.map(({ id, nodes }) => ({ id, targets: nodes.map((node) => node.target) })),
  ).toEqual([])
}
