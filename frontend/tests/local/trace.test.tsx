import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { Execution } from '@/local/api'
import { TraceEvidence } from '@/local/TraceEvidence'

type Trace = NonNullable<Execution['trace']>
type Span = Trace['spans'][number]

function renderSpan(changes: Partial<Span>, truncated = false, elapsed: string | null = null) {
  const span: Span = {
    id: 'synthetic',
    name: 'Fictional span',
    operation: 'tool',
    fields: {},
    conflicts: [],
    conflict_values: {},
    tool_flags: [],
    ...changes,
  }
  return renderToStaticMarkup(
    <TraceEvidence
      trace={{
        model_calls: 0,
        elapsed_ns: elapsed,
        unlinked_logs: 0,
        unlinked_log_evidence: [],
        truncated,
        spans: [span],
      }}
    />,
  )
}

it.each([
  [null, 'Unknown'],
  ['0', '0 ns'],
  ['999', '999 ns'],
  ['1250', '1.25 µs'],
  ['13000000', '13 ms'],
  ['1988000000', '1.988 s'],
  ['9007199254740993', '9007199.254740993 s'],
])('shows elapsed time %s in readable units without rounding', (value, expected) => {
  const html = renderSpan({}, false, value)
  expect(html).toContain('>' + expected + '</dd>')
  if (value) expect(html).toContain('title="' + value + ' ns"')
})

it('keeps visually identical typed conflict values distinct', () => {
  const html = renderSpan({
    conflicts: ['flag', 'count'],
    conflict_values: {
      flag: [
        { text: 'true', kind: 'boolean' },
        { text: 'true', kind: 'string' },
      ],
      count: [
        { text: '8', kind: 'integer' },
        { text: '8', kind: 'string' },
      ],
    },
  })
  expect(html).toMatch(/>boolean<\/span><pre[^>]*>true<\/pre>/)
  expect(html).toMatch(/>string<\/span><pre[^>]*>true<\/pre>/)
  expect(html).toMatch(/>integer<\/span><pre[^>]*>8<\/pre>/)
  expect(html).toMatch(/>string<\/span><pre[^>]*>8<\/pre>/)
})

it('does not infer failure or missing result from an empty projected span', () => {
  const unspecified = renderSpan({})
  expect(unspecified).not.toContain('Tool failure')
  expect(unspecified).not.toContain('Missing tool result')

  const failed = renderSpan({ tool_flags: ['failed'] })
  expect(failed).toContain('Tool failure')
  expect(failed).not.toContain('Missing tool result')

  const missing = renderSpan({ tool_flags: ['missing'] })
  expect(missing).toContain('Missing tool result')
  expect(missing).not.toContain('Tool failure')
})

it('does not blame the size of a trace for evidence it leaves out', () => {
  const notice = 'Some saved evidence is missing from this view.'
  expect(renderSpan({}, true)).toContain(notice)
  expect(renderSpan({}, true)).not.toContain('too large')
  expect(renderSpan({})).not.toContain(notice)
})
