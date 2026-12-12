import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { resultLabel, ToolDetails } from '@/trace/ToolDetails'
import type { ToolCall } from '@/model'

it('keeps absent, empty, truncated and failed results distinct', () => {
  const calls: ToolCall['result'][] = [
    { kind: 'missing' },
    { kind: 'error', message: 'Incomplete schema' },
    { kind: 'rows', rows: [] },
    { kind: 'text', text: 'No…', truncated: true },
  ]
  const labels = calls.map(resultLabel)
  expect(new Set(labels).size).toBe(calls.length)
})

it('renders tool text literally, even if it looks like markup', () => {
  const call: ToolCall = {
    id: 'imported',
    name: 'lookup',
    latencyMs: 123,
    arguments: { query: '<code>query</code>' },
    result: { kind: 'text', text: '<b>raw text</b>' },
  }
  const html = renderToStaticMarkup(<ToolDetails call={call} />)
  expect(html).toContain('&lt;b&gt;raw text&lt;/b&gt;')
  expect(html).toContain('&lt;code&gt;query&lt;/code&gt;')
})
