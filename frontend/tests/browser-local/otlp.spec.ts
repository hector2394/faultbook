import { expect, test, type Page } from '@playwright/test'
import { restrictToLocal, unlock } from './checks'

const traceId = 'ab'.repeat(16)
const spanId = 'cd'.repeat(8)
const source = 'otlp-meter'
const modelCall = 'generate_content meter'
const spanReply = 'Span reading: 18 MWh.'
const logReply = 'Log reading: 20 MWh.'
const toolResult = 'gen_ai.tool.call.result'

function message(key: string, role: string, content: string) {
  return {
    key: 'gen_ai.' + key + '.messages',
    value: { stringValue: JSON.stringify([{ role, parts: [{ type: 'text', content }] }]) },
  }
}

const span = {
  traceId,
  spanId,
  name: modelCall,
  startTimeUnixNano: '10',
  endTimeUnixNano: '20',
  attributes: [
    message('input', 'user', 'What did the trace meter record?'),
    message('output', 'assistant', spanReply),
  ],
}
const toolSpan = {
  traceId,
  parentSpanId: spanId,
  startTimeUnixNano: '15',
  endTimeUnixNano: '16',
}
const typedTool = {
  ...toolSpan,
  spanId: 'ef'.repeat(8),
  name: 'execute_tool check availability',
  attributes: [{ key: toolResult, value: { boolValue: false } }],
}
const failedTool = {
  ...toolSpan,
  spanId: '12'.repeat(8),
  name: 'execute_tool fetch reading',
  status: { code: 2 },
  attributes: [{ key: toolResult, value: { stringValue: '{"error":"fixture timeout"}' } }],
}
const missingTool = {
  ...toolSpan,
  spanId: '23'.repeat(8),
  name: 'execute_tool verify sample',
}

const spans = Buffer.from(
  JSON.stringify(
    { resourceSpans: [{ scopeSpans: [{ spans: [span, typedTool, failedTool, missingTool] }] }] },
    null,
    2,
  ),
)
const log = {
  traceId,
  spanId,
  observedTimeUnixNano: '19',
  eventName: 'gen_ai.client.inference.operation.details',
  attributes: [message('output', 'assistant', logReply)],
}
const typedToolLog = {
  traceId,
  spanId: typedTool.spanId,
  observedTimeUnixNano: '16',
  attributes: [{ key: toolResult, value: { stringValue: 'false' } }],
}
const logs = Buffer.from(
  JSON.stringify({ resourceLogs: [{ scopeLogs: [{ logRecords: [log, typedToolLog] }] }] }),
)

async function stageOtlp(page: Page, filename: string, buffer: Buffer) {
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  const next = page.getByRole('button', { name: 'Import another file', exact: true })
  if (await next.isVisible()) await next.click()
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: filename,
    mimeType: 'application/x-ndjson',
    buffer,
  })
  await page.getByRole('textbox', { name: /^Source/ }).fill(source)
  await expect(page.getByRole('textbox', { name: /^Synthetic JSON template/ })).toHaveCount(0)
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Confirm import', exact: true })).toBeEnabled()
  await expect(page.getByText('OTLP file recognized.', { exact: true })).toBeVisible()
  await expect(page.getByRole('textbox', { name: /^Synthetic JSON template/ })).toHaveCount(0)
}

async function confirm(page: Page) {
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Import complete' })).toBeVisible()
}

async function itemLinks(page: Page) {
  await expect(page.getByRole('heading', { name: 'Items', exact: true })).toBeVisible()
  await expect(page.getByText('Loading executions…', { exact: true })).toHaveCount(0)
  return page
    .locator('main a[href^="#/items/"]')
    .evaluateAll((links) => links.map((link) => link.getAttribute('href') ?? ''))
}

test('OTLP detection saves one trace and preserves conflicting span and log evidence', async ({
  page,
  browser,
  baseURL,
}) => {
  if (!baseURL) throw new Error('Missing local service URL')
  const externalRequests: string[] = []
  await restrictToLocal(page.context(), baseURL, externalRequests)
  await unlock(page)
  const freshContext = await browser.newContext({ baseURL, serviceWorkers: 'block' })
  try {
    await restrictToLocal(freshContext, baseURL, externalRequests)
    const fresh = await freshContext.newPage()
    await unlock(fresh)
    const before = await itemLinks(fresh)

    await stageOtlp(page, 'spans.jsonl', spans)
    await fresh.reload()
    expect(await itemLinks(fresh)).toEqual(before)
    await confirm(page)
    await fresh.reload()
    const after = await itemLinks(fresh)
    expect(after).toHaveLength(before.length + 1)
    const [savedLink] = after.filter((link) => !before.includes(link))
    if (!savedLink) throw new Error('Missing durable trace link')

    await fresh.goto('/' + savedLink)
    await fresh.reload()
    await expect(fresh.getByText(traceId, { exact: true })).toBeVisible()
    const trace = fresh.getByRole('region', { name: 'Trace evidence', exact: true })
    await trace.getByText(modelCall, { exact: true }).click()
    await expect(trace.getByText(spanReply, { exact: false }).first()).toBeVisible()
    await expect(trace.getByText(logReply, { exact: false })).toHaveCount(0)

    await stageOtlp(page, 'renamed-spans.jsonl', spans)
    await confirm(page)
    await expect(page.getByText(/already imported/i)).toBeVisible()
    await fresh.goto('/#/items')
    expect(await itemLinks(fresh)).toEqual(after)

    await stageOtlp(page, 'logs.jsonl', logs)
    await fresh.goto('/' + savedLink)
    await fresh.reload()
    await trace.getByText(modelCall, { exact: true }).click()
    await expect(trace.getByText(spanReply, { exact: false }).first()).toBeVisible()
    await expect(trace.getByText(logReply, { exact: false })).toHaveCount(0)
    await confirm(page)
    await fresh.goto('/#/items')
    expect(await itemLinks(fresh)).toEqual(after)
    await fresh.goto('/' + savedLink)
    await fresh.reload()
    const model = trace.getByText(modelCall, { exact: true })
    await expect(model).toHaveCount(1)
    const calls = trace.getByText('Model calls', { exact: true }).locator('..')
    await expect(calls.getByText('1', { exact: true })).toBeVisible()
    await model.click()
    const conflict = trace
      .getByText('Conflict: gen_ai.output.messages', { exact: true })
      .locator('..')
    await expect(conflict.getByText(spanReply, { exact: false })).toBeVisible()
    await expect(conflict.getByText(logReply, { exact: false })).toBeVisible()
    await trace.getByText(typedTool.name, { exact: true }).click()
    const typedConflict = trace.getByText('Conflict: ' + toolResult, { exact: true }).locator('..')
    const variants = typedConflict.getByRole('listitem')
    await expect(variants).toHaveCount(2)
    for (const kind of [/^boolean$/i, /^string$/i]) {
      const variant = variants.filter({ has: fresh.getByText(kind) })
      await expect(variant.getByText('false', { exact: true })).toBeVisible()
    }
    for (const [name, expected, other] of [
      [failedTool.name, 'Tool failure', 'Missing tool result'],
      [missingTool.name, 'Missing tool result', 'Tool failure'],
    ] as const) {
      const summary = trace.getByText(name, { exact: true }).locator('..')
      await expect(summary.getByText(expected, { exact: true })).toBeVisible()
      await expect(summary.getByText(other, { exact: true })).toHaveCount(0)
    }
    expect(externalRequests).toEqual([])
  } finally {
    await freshContext.close()
  }
})
