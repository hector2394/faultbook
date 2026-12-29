import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { Execution } from '@/local/api'
import { ExecutionDetail } from '@/local/ItemsPage'

const item: Execution = {
  id: 'one',
  source: 'meter',
  execution_id: null,
  execution_id_kind: null,
  input: 'Raw request',
  input_kind: 'string',
  outcome: { state: 'response', text: 'Raw reply', kind: 'string' },
  reference: 'Private reference',
  reference_kind: 'string',
  conflicting: false,
  unresolved: false,
  trace: null,
  trace_unavailable: false,
}

it.each([
  ['missing', 'No final answer was recorded.'],
  ['ambiguous', 'does not identify a single final answer'],
  ['conflicting', 'Resolve the evidence conflict'],
  ['unavailable', 'The final answer is unavailable.'],
  ['error', 'The run ended in an error.'],
] as const)('keeps %s evidence out of the answer', (answer, notice) => {
  const review = { question: answer, answer, retry: null }
  const html = renderToStaticMarkup(<ExecutionDetail item={{ ...item, review }} inQueue />)
  expect(html).toContain(notice)
  expect(html).not.toContain('Raw request')
  expect(html).not.toContain('Raw reply')
  expect(html).not.toContain('Private reference')
})

it('marks a shortened reply and keeps the review summary out of blind labeling', () => {
  const value = { text: 'Recorded words…', kind: 'string' as const, truncated: true }
  const trace: Execution = {
    ...item,
    input_kind: 'array',
    outcome: { state: 'unresolved' },
    review: { question: 'missing', answer: value, retry: 'Retry outcome unclear.' },
  }
  const queue = renderToStaticMarkup(<ExecutionDetail item={trace} inQueue />)
  expect(queue).toContain('Recorded words…')
  expect(queue).toContain('Only the start of the final answer is shown.')
  const blind = renderToStaticMarkup(<ExecutionDetail item={trace} blind />)
  expect(blind).not.toContain('Recorded words…')
  expect(blind).not.toContain('Retry outcome unclear.')
  expect(blind).not.toContain('Private reference')
})
