import { expect, type Page } from '@playwright/test'
import { itemLinks, linkTo, openReview, test } from './evidence-fixtures'

const traceId = 'c3'.repeat(16)
const spanId = 'd1'.repeat(8)
const modelCall = 'generate_content readings'
const outputField = 'gen_ai.output.messages'
const chosenAnswer = 'The first log reports 18 MWh.'
const otherAnswer = 'The second log reports 20 MWh.'

const spans = {
  resourceSpans: [
    {
      scopeSpans: [
        {
          spans: [
            {
              traceId,
              spanId,
              name: modelCall,
              startTimeUnixNano: '10',
              endTimeUnixNano: '20',
              attributes: [
                { key: 'case_study.question_id', value: { stringValue: 'meter-reading' } },
                {
                  key: 'gen_ai.input.messages',
                  value: {
                    stringValue:
                      '[{"role":"user","parts":[{"type":"text","content":"Read the meter."}]}]',
                  },
                },
              ],
            },
          ],
        },
      ],
    },
  ],
}

function logs(answer: string) {
  return {
    resourceLogs: [
      {
        scopeLogs: [
          {
            logRecords: [
              {
                traceId,
                spanId,
                observedTimeUnixNano: '18',
                eventName: 'gen_ai.client.inference.operation.details',
                attributes: [
                  {
                    key: outputField,
                    value: {
                      stringValue: JSON.stringify([
                        { role: 'assistant', parts: [{ type: 'text', content: answer }] },
                      ]),
                    },
                  },
                ],
              },
            ],
          },
        ],
      },
    ],
  }
}

async function upload(page: Page, filename: string, document: object, another = false) {
  await page.getByRole('link', { name: 'Import', exact: true }).click()
  if (another) await page.getByRole('button', { name: 'Import another file', exact: true }).click()
  await page.getByRole('textbox', { name: /^Source/ }).fill('synthetic-trace')
  await page.getByLabel('Execution file', { exact: true }).setInputFiles({
    name: filename,
    mimeType: 'application/x-ndjson',
    buffer: Buffer.from(JSON.stringify(document)),
  })
  await page.getByRole('button', { name: 'Check file format', exact: true }).click()
  await expect(page.getByText('OTLP file recognized.', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Confirm import', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Import complete', exact: true })).toBeVisible()
}

test('uses the saved OTLP choice in the current trace without changing either archived log', async ({
  workspace: { page },
}) => {
  await upload(page, 'spans.jsonl', spans)
  const [detail] = await itemLinks(page, 1)
  if (!detail) throw new Error('Missing execution')
  await upload(page, 'first-log.jsonl', logs(chosenAnswer), true)
  await upload(page, 'second-log.jsonl', logs(otherAnswer), true)
  expect(await itemLinks(page, 1)).toEqual([detail])
  await page.goto('/' + detail)

  const first = await linkTo(page.getByRole('link', { name: 'Open version 2', exact: true }))
  const second = await linkTo(page.getByRole('link', { name: 'Open version 3', exact: true }))
  const trace = page.getByRole('region', { name: 'Trace evidence', exact: true })
  await trace.getByText(modelCall, { exact: true }).click()
  const conflict = trace.getByText('Conflict: ' + outputField, { exact: true })
  await expect(conflict).toBeVisible()
  await expect(trace).toContainText(chosenAnswer)
  await expect(trace).toContainText(otherAnswer)

  await openReview(page)
  const form = page.getByRole('form', {
    name: /^gen_ai\.output\.messages conflict · Span [a-f0-9]{16}$/,
  })
  await form.getByRole('listitem').filter({ hasText: chosenAnswer }).getByRole('radio').check()
  const reason = 'The first log was recorded during the measured run.'
  await form.getByLabel('Reason', { exact: true }).fill(reason)
  await form.getByRole('button', { name: 'Save decision', exact: true }).click()
  await expect(page.getByText(reason, { exact: true })).toBeVisible()
  await page.getByRole('link', { name: 'Back to execution', exact: true }).click()
  await trace.getByText(modelCall, { exact: true }).click()
  await expect(conflict).toHaveCount(0)
  await expect(trace.getByText(outputField, { exact: true }).locator('..')).toContainText(
    chosenAnswer,
  )
  await expect(trace).not.toContainText(otherAnswer)
  expect(new URL(page.url()).hash).toBe(detail)

  for (const [link, filename, answer, excluded] of [
    [first, 'first-log.jsonl', chosenAnswer, otherAnswer],
    [second, 'second-log.jsonl', otherAnswer, chosenAnswer],
  ] as const) {
    await page.goto('/' + link)
    await expect(page.getByRole('heading', { name: 'Evidence version', exact: true })).toBeVisible()
    await expect(page.getByText(filename, { exact: true })).toBeVisible()
    const observed = page.getByRole('region', { name: 'Observed evidence', exact: true })
    await expect(observed).toContainText(answer)
    await expect(observed).not.toContainText(excluded)
  }
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const answer = page.getByRole('region', { name: 'Actual response' })
  await expect(answer).toContainText(chosenAnswer)
  await expect(answer).not.toContainText(otherAnswer)
})

test('lets keyboard users scroll a short value with many lines', async ({ workspace: { page } }) => {
  const readings = Array.from({ length: 60 }, (_, line) => `row ${line}`).join('\n')
  const call = 'execute_tool readings'
  await upload(page, 'tool.jsonl', {
    resourceSpans: [
      {
        scopeSpans: [
          {
            spans: [
              {
                traceId,
                spanId,
                name: call,
                attributes: [
                  { key: 'gen_ai.operation.name', value: { stringValue: 'execute_tool' } },
                  { key: 'gen_ai.tool.name', value: { stringValue: 'readings' } },
                  { key: 'gen_ai.tool.call.result', value: { stringValue: readings } },
                ],
              },
            ],
          },
        ],
      },
    ],
  })
  const [detail] = await itemLinks(page, 1)
  await page.goto('/' + detail)
  const trace = page.getByRole('region', { name: 'Trace evidence', exact: true })
  await trace.getByText(call, { exact: true }).click()
  const result = trace.locator('pre').filter({ hasText: 'row 59' })
  await expect(result).toHaveAttribute('tabindex', '0')
  await result.focus()
  await page.keyboard.press('End')
  await expect.poll(() => result.evaluate((box) => box.scrollTop)).toBeGreaterThan(0)
  await expect(trace.locator('pre[tabindex]')).toHaveCount(1)
})

test('keeps a decision on screen while another save holds the project', async ({
  workspace: { page },
}) => {
  await upload(page, 'spans.jsonl', spans)
  await upload(page, 'first-log.jsonl', logs(chosenAnswer), true)
  await upload(page, 'second-log.jsonl', logs(otherAnswer), true)
  const [detail] = await itemLinks(page, 1)
  await page.goto('/' + detail)
  await openReview(page)
  const form = page.getByRole('form', { name: /^gen_ai\.output\.messages conflict/ })
  const choice = form.getByRole('listitem').filter({ hasText: chosenAnswer }).getByRole('radio')
  await choice.check()
  const reason = form.getByLabel('Reason', { exact: true })
  await reason.fill('The first log was recorded during the measured run.')

  const saves = /\/api\/items\/[^/]+\/review$/
  await page.route(saves, (route) =>
    route.fulfill({ status: 503, json: { detail: 'project_busy' } }),
  )
  const save = form.getByRole('button', { name: 'Save decision', exact: true })
  await save.click()
  await expect(page.getByRole('alert')).toHaveText(
    'Another save is still running. Wait a moment, then try again.',
  )
  await expect(choice).toBeChecked()
  await expect(reason).toHaveValue('The first log was recorded during the measured run.')

  await page.unroute(saves)
  await save.click()
  await expect(page.getByText('Decision saved.', { exact: true })).toBeVisible()
})

test('long tool names and execution IDs fit a phone and expand on the first shortcut', async ({
  workspace: { page },
}) => {
  const name = 'execute_tool ' + 'reading_'.repeat(24)
  const tool = {
    traceId,
    spanId,
    name,
    attributes: [
      { key: 'gen_ai.operation.name', value: { stringValue: 'execute_tool' } },
      { key: 'gen_ai.tool.call.result', value: { stringValue: 'Stored reading' } },
    ],
  }
  const calls = Array.from({ length: 79 }, (_, i) => ({
    traceId,
    spanId: (i + 1).toString(16).padStart(16, '0'),
    name: 'execute_tool meter_' + i,
    attributes: [
      { key: 'gen_ai.tool.call.arguments', value: { stringValue: 'Meter ' + i } },
      { key: 'gen_ai.tool.call.result', value: { stringValue: 'Reading ' + i } },
    ],
  }))
  await upload(page, 'tool.jsonl', {
    resourceSpans: [{ scopeSpans: [{ spans: [tool, ...calls] }] }],
  })
  const [detail] = await itemLinks(page, 1)
  await page.setViewportSize({ width: 320, height: 640 })
  await page.goto('/' + detail)
  const trace = page.getByRole('region', { name: 'Trace evidence', exact: true })
  await trace.getByText(name, { exact: true }).click()
  await expect(trace.getByText('Stored reading', { exact: true })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)

  await page.evaluate(() => {
    document.documentElement.style.fontSize = '125%'
    document.body.style.fontSize = '1rem'
    document.querySelector('nav')!.style.letterSpacing = '0.12em'
  })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320)
  await page.evaluate(() => {
    const firstRender = new MutationObserver(() => {
      if (!document.querySelector('[aria-label="Review decision"]')) return
      firstRender.disconnect()
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'e', bubbles: true }))
    })
    firstRender.observe(document.body, { childList: true, subtree: true })
  })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await expect(trace).toHaveCount(1)
  await expect(page.getByRole('heading', { level: 1 })).toHaveCount(1)
  await expect(trace.locator('details[open]')).toHaveCount(80)
  await expect(trace.getByText('Stored reading', { exact: true })).toBeVisible()
  expect(await trace.evaluate((node) => node.scrollWidth - node.clientWidth)).toBe(0)
  await page.keyboard.press('e')
  await expect(trace.getByText('Stored reading', { exact: true })).toBeHidden()
})

test('a very long span name fits the disclosure and stays readable in full', async ({
  workspace: { page },
}) => {
  const name = 'execute_tool ' + 'w'.repeat(242) + '🔌' + 'w'.repeat(524288) + '-last'
  const tool = {
    traceId,
    spanId,
    name,
    attributes: [{ key: 'gen_ai.operation.name', value: { stringValue: 'execute_tool' } }],
  }
  await upload(page, 'tool.jsonl', {
    resourceSpans: [{ scopeSpans: [{ spans: [tool] }] }],
  })
  await page.setViewportSize({ width: 320, height: 640 })
  await page.addStyleTag({ content: 'html { font-size: 200% } body { font-size: 0.875rem }' })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  const call = page.locator('details[data-span]')
  const summary = call.locator('summary')
  await summary.focus()
  await expect(summary).toBeInViewport({ ratio: 1 })
  await page.keyboard.press('Enter')
  const full = call.locator('pre').filter({ hasText: '-last' })
  await expect(full).toHaveAttribute('tabindex', '0')
  expect(await full.evaluate((box, expected) => box.textContent === expected, name)).toBe(true)
  await full.focus()
  await page.keyboard.press('End')
  await expect.poll(() => full.evaluate((el) => el.scrollTop)).toBeGreaterThan(0)
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  const picker = page.getByLabel('Link a tool call')
  await picker.selectOption(spanId)
  const title = await picker.locator('option:checked').innerText()
  await expect(summary).toContainText(title.split(' · ')[1]!)
  expect(title).not.toMatch(/[\uD800-\uDFFF]/u)
})

test('inspecting a saved failure moves the keyboard to the linked call', async ({
  workspace: { page },
}) => {
  const tool = { traceId, spanId, name: 'execute_tool meter' }
  await upload(page, 'calls.jsonl', {
    resourceSpans: [{ scopeSpans: [{ spans: [tool] }] }],
  })
  await page.setViewportSize({ width: 360, height: 640 })
  await page.getByRole('link', { name: 'Review', exact: true }).click()
  await page.getByRole('button', { name: /^Fail\b/ }).click()
  await page.getByLabel('First problem').fill('Missing reading')
  await page.getByLabel('Link a tool call').selectOption(spanId)
  await page.getByRole('button', { name: 'Save failure' }).click()
  await page.getByRole('button', { name: 'Inspect linked call' }).press('Enter')
  const linked = page.locator('details[data-span][open] summary')
  await expect(linked).toBeFocused()
  await expect(linked).toBeInViewport()
  await page.keyboard.press('Enter')
  await expect(linked).toHaveCount(0)
})
