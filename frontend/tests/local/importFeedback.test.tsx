import { renderToStaticMarkup } from 'react-dom/server'
import { expect, it } from 'vitest'
import { ImportFeedback } from '@/local/ImportFeedback'

it('offers a restart only for an interrupted or expired precommit draft', () => {
  for (const status of ['interrupted', 'expired'] as const) {
    const html = renderToStaticMarkup(
      <ImportFeedback
        busy=""
        job={{ id: 'synthetic', format: 'otlp', split: 'development', status }}
      />,
    )
    expect(html).toContain('The draft was not saved.')
    expect(html).toContain('Choose the file again')
  }
})

it('never describes an unconfirmed save as an unsaved draft', () => {
  const html = renderToStaticMarkup(
    <ImportFeedback
      busy=""
      job={{ id: 'synthetic', format: 'jsonl', split: 'development', status: 'unconfirmed' }}
    />,
  )
  expect(html).toContain('Saving could not be confirmed.')
  expect(html).toContain('View items')
  expect(html).not.toContain('was not saved')
  expect(html).not.toContain('Choose the file again')
})

it.each([
  ['mapping_too_large', 'it exceeds the size limit for saved mappings'],
  ['template_shape_incomplete', 'the file structure differs from this mapping'],
  ['mapping_not_displayable', 'some field selections cannot be displayed safely'],
] as const)(
  'reports a successful import and a separate mapping-reuse limit for %s',
  (reason, explanation) => {
    const html = renderToStaticMarkup(
      <ImportFeedback
        busy=""
        job={{
          id: 'synthetic',
          format: 'jsonl',
          split: 'development',
          status: 'complete',
          summary: {
            new: 1,
            unchanged: 0,
            enriched: 0,
            conflicting: 0,
            unresolved: 0,
            restricted: 0,
            replay: false,
          },
          mappingReuseUnavailable: reason,
        }}
      />,
    )
    expect(html).toContain('Import complete')
    expect(html).toContain('View items')
    expect(html).toContain('Mapping not saved for reuse: ' + explanation + '.')
    expect(html).not.toContain('The file could not be imported')
    expect(html).not.toContain('previous mapping')
  },
)

it.each(['test', 'audit'] as const)(
  'shows only counts with no item link for a %s receipt',
  (split) => {
    const html = renderToStaticMarkup(
      <ImportFeedback
        busy=""
        job={{
          id: 'opaque-receipt',
          format: 'otlp',
          split,
          status: 'complete',
          summary: {
            new: 1,
            unchanged: 0,
            enriched: 0,
            conflicting: 7,
            unresolved: 6,
            restricted: 3,
            replay: true,
          },
          mappingReuseUnavailable: 'template_shape_incomplete',
        }}
      />,
    )
    expect(html).toContain('Import complete')
    expect(html).toContain('<p>Reserved ' + split + '</p>')
    expect(html).toContain('Restricted executions')
    expect(html).toContain('>3</dd>')
    expect(html).not.toContain('>7</dd>')
    expect(html).not.toContain('already imported')
    expect(html).not.toContain('Mapping not saved for reuse')
    expect(html).not.toContain('View items')
    expect(html).not.toContain('opaque-receipt')
  },
)

it('does not describe arbitrary diagnostic keys in a reserved validation failure', () => {
  const html = renderToStaticMarkup(
    <ImportFeedback
      busy=""
      job={{
        id: 'opaque-receipt',
        format: 'jsonl',
        split: 'test',
        status: 'rejected',
        rows: 4,
        errors: { 'private-looking diagnostic': 3 },
        savedMapping: null,
      }}
    />,
  )
  expect(html).toContain('Validation issues: 3.')
  expect(html).not.toContain('private-looking diagnostic')
  expect(html).not.toContain('opaque-receipt')
})

const repeatedRows = {
  id: 'synthetic',
  format: 'jsonl' as const,
  split: 'development' as const,
  rows: 20,
  rowSummary: {
    executions: 19,
    duplicate_rows: 1,
    anonymous_rows: 0,
    examples: [{ first_line: 7, repeated_line: 12 }],
  },
}

const ready = { status: 'ready', errors: {}, savedMapping: null } as const
const complete = {
  status: 'complete',
  summary: {
    new: 19,
    unchanged: 0,
    enriched: 0,
    conflicting: 0,
    unresolved: 0,
    restricted: 0,
    replay: false,
  },
  mappingReuseUnavailable: null,
} as const

it.each([ready, complete])('explains an exact repeat when $status', (stage) => {
  const html = renderToStaticMarkup(<ImportFeedback busy="" job={{ ...repeatedRows, ...stage }} />)
  expect(html).toContain('20 rows')
  expect(html).toContain('19 unique executions')
  expect(html).toContain('1 duplicate row')
  expect(html).toContain('Line 12 repeats line 7.')
  expect(html).not.toContain('missing execution')
})

it.each([ready, complete])('explains the anonymous row limit when $status', (stage) => {
  const rowSummary = { executions: 20, duplicate_rows: 0, anonymous_rows: 20, examples: [] }
  const html = renderToStaticMarkup(
    <ImportFeedback busy="" job={{ ...repeatedRows, ...stage, rowSummary }} />,
  )
  expect(html).toContain('20 rows without a mapped execution ID')
  expect(html).toContain('cannot check them for duplicates')
  expect(html).not.toContain('unique executions')
  expect(html).not.toContain('duplicate row')
})

it.each([ready, complete])('hides the row summary for reserved files when $status', (stage) => {
  const html = renderToStaticMarkup(
    <ImportFeedback busy="" job={{ ...repeatedRows, ...stage, split: 'audit' }} />,
  )
  expect(html).not.toContain('unique executions')
  expect(html).not.toContain('duplicate row')
  expect(html).not.toContain('Line 12')
})

it('separates the anonymous row from repeats with known IDs', () => {
  const rowSummary = { ...repeatedRows.rowSummary, anonymous_rows: 1 }
  const html = renderToStaticMarkup(
    <ImportFeedback busy="" job={{ ...repeatedRows, ...ready, rowSummary }} />,
  )
  expect(html).toContain('1 duplicate row')
  expect(html).toContain('1 row without a mapped execution ID')
  expect(html).toContain('cannot check it for duplicates')
})

it('hides duplicate lines for a development file containing reserved runs', () => {
  const summary = { ...complete.summary, restricted: 1 }
  const html = renderToStaticMarkup(
    <ImportFeedback busy="" job={{ ...repeatedRows, ...complete, summary }} />,
  )
  expect(html).not.toContain('duplicate row')
  expect(html).not.toContain('Line 12')
})
