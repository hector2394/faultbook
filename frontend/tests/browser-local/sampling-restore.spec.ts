import { expect, type Page } from '@playwright/test'
import { openAccess, restrictToLocal } from './checks'
import { test } from './recovery-service'

const span = {
  traceId: '51'.repeat(16),
  spanId: '72'.repeat(8),
  name: 'synthetic_reserved_span_not_for_display',
  startTimeUnixNano: '10',
  endTimeUnixNano: '20',
  attributes: [
    {
      key: 'gen_ai.output.messages',
      value: {
        stringValue: JSON.stringify([
          { role: 'assistant', parts: [{ type: 'text', content: 'reserved answer marker' }] },
        ]),
      },
    },
  ],
}
const fixture = Buffer.from(
  JSON.stringify({ resourceSpans: [{ scopeSpans: [{ spans: [span] }] }] }),
)
const privateMarkers = [span.traceId, span.spanId, span.name, 'reserved answer marker']
const roles = [
  ['Reserved test', 'Reserved audit'],
  ['Reserved audit', 'Reserved test'],
] as const

async function expectNoReservedEvidence(page: Page) {
  for (const marker of privateMarkers) await expect(page.locator('main')).not.toContainText(marker)
  await expect(page.getByRole('link', { name: 'View items', exact: true })).toHaveCount(0)
  await expect(page.locator('main a[href^="#/items/"]')).toHaveCount(0)
}

for (const [label, other] of roles) {
  test(`keeps ${label} fixed on a restored OTLP draft and its counts-only receipt`, async ({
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
      const selector = page.getByRole('combobox', { name: 'Sampling role', exact: true })
      await selector.selectOption({ label })
      await page.getByLabel('Execution file', { exact: true }).setInputFiles({
        name: 'reserved-spans.jsonl',
        mimeType: 'application/x-ndjson',
        buffer: fixture,
      })
      await page.getByRole('textbox', { name: /^Source/ }).fill('sampled-traces')
      await page.getByRole('button', { name: 'Check file format', exact: true }).click()
      const confirm = page.getByRole('button', { name: 'Confirm import', exact: true })
      await expect(confirm).toBeEnabled()

      await page.reload()
      const protection = page.getByRole('region', { name: 'Sampling protection', exact: true })
      await expect(protection.getByRole('heading', { name: label, exact: true })).toBeVisible()
      await expect(protection.getByText(other, { exact: true })).toHaveCount(0)
      await expect(selector).toHaveCount(0)
      await expect(
        page.getByText('Full file checked: 1 observation. Nothing has been saved yet.', {
          exact: true,
        }),
      ).toBeVisible()
      await expectNoReservedEvidence(page)

      await confirm.click()
      const receipt = page
        .getByRole('status')
        .filter({ has: page.getByRole('heading', { name: 'Import complete', exact: true }) })
      await expect(receipt.getByText(label, { exact: true })).toBeVisible()
      await page.reload()
      await expect(receipt.getByText(label, { exact: true })).toBeVisible()
      await expect(receipt.getByText(other, { exact: true })).toHaveCount(0)
      await expect(receipt.locator('dt')).toHaveText(['Restricted executions'])
      await expect(receipt.locator('dd')).toHaveText(['1'])
      await expectNoReservedEvidence(page)
      expect(externalRequests).toEqual([])
    } finally {
      await context.close()
    }
  })
}
