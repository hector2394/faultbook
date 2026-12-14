import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import type { EvidenceReview, EvidenceSource } from '@/local/api'
import { RecordedIdentifiers, VersionSource } from '@/local/evidence/EvidenceHistory'
import { ReviewCases } from '@/local/evidence/ReviewCases'

const original: EvidenceSource = {
  id: 'preserved-version',
  source: 'Fictional meter',
  filename: 'original.jsonl',
  adapter: 'jsonl',
  origin: null,
  versions: { prompt: 'template-3' },
}

const review: EvidenceReview = {
  run: {
    item: 'root-item',
    source: original.source,
    execution_id: null,
    input: null,
    outcome: null,
  },
  snapshot: 'opaque',
  conflicts: [
    {
      label: 'Actual response',
      options: [
        {
          id: 'choice-1',
          item: 'original-item',
          value: { text: '8', kind: 'integer', truncated: false },
          sources: [original],
        },
        {
          id: 'choice-2',
          item: 'other-item',
          value: { text: '8', kind: 'string', truncated: false },
          sources: [],
        },
      ],
    },
  ],
  matches: [],
  input: null,
  decisions: [],
  truncated: false,
}

it('links a typed alternative to its own exact item and contributing source version', () => {
  const html = renderToStaticMarkup(
    <ReviewCases project="project" review={review} disabled={false} />,
  )
  expect(html).toContain('#/items/project/original-item/versions/preserved-version')
  expect(html).not.toContain('#/items/project/root-item/versions/preserved-version')
  expect(html).toContain('No source version link is available.')
  expect(html).toMatch(/>integer<\/span><pre[^>]*>8<\/pre>/)
  expect(html).toMatch(/>string<\/span><pre[^>]*>8<\/pre>/)
  expect(html).not.toContain('Save decision')
  expect(html).not.toContain('type="radio"')
})

it('renders recorded provenance and marks rather than fills absent versions', () => {
  const html = renderToStaticMarkup(<VersionSource entry={original} />)
  expect(html).toContain('original.jsonl')
  expect(html).toMatch(/>Prompt<\/dt><dd[^>]*>template-3<\/dd>/)
  expect(html).toMatch(/>Origin<\/dt><dd[^>]*>Unknown<\/dd>/)
  expect(html).toMatch(/>Model<\/dt><dd[^>]*>Unknown<\/dd>/)
})

it('shows a declared sampling method without implying independent eligibility', () => {
  const html = renderToStaticMarkup(
    <VersionSource
      entry={{ ...original, selection: { method: 'random', owner_declared: true } }}
    />,
  )
  expect(html).toContain('Random draw (owner-declared)')
  expect(html).not.toContain('eligible')
  const absent = renderToStaticMarkup(<VersionSource entry={original} />)
  expect(absent).toMatch(/>Sampling method<\/dt><dd[^>]*>Unknown<\/dd>/)
})

it('preserves the exact typed producer ID and marks an unrecorded archived ID unknown', () => {
  const html = renderToStaticMarkup(
    <RecordedIdentifiers
      input_id={{ text: '9007199254740993', kind: 'integer', truncated: false }}
    />,
  )
  expect(html).toMatch(/>integer<\/span><pre[^>]*>9007199254740993<\/pre>/)
  expect(html).toMatch(/>Producer execution ID<\/dt><dd>Unknown<\/dd>/)
})
