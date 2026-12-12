import { expect, it } from 'vitest'
import { sample } from '@/fixtures/sample'
import { compareItems } from '@/ingest/comparison'
import { selectedVersion, type Item, type Workspace } from '@/ingest/display'
import { createMeterRun } from '@/ingest/traces'
import { fixture } from '@/ingest/fixture'
import { stage } from '@/ingest/staging'
import { evidenceLink, getRoute, itemLink } from '@/layout/navigation'

const empty: Workspace = { items: [], mappings: new Map() }
const selected = { source: 'grid', role: 'development' } as const
const execution = '#/items/grid%2Frun-003'

it('reopens a decision on changed call evidence even when the answer matches', () => {
  const original = importBatch(importBatch(empty, 'spans'), 'logs').items[2]!
  const chosen: Item = {
    ...original,
    resolution: { choice: { kind: 'batch', batch: 'logs' }, reason: 'Use the log.' },
  }
  expect(selectedVersion(chosen)?.trace.answer).toContain('17 MWh')
  const another = createMeterRun({ ...selected, example: 'scale' }, 3)
  expect(another.trace.answer).toBe(original.trace.answer)
  another.trace.calls[0]!.result = { kind: 'missing' }
  const { item, outcome } = compareItems(
    { ...chosen, batches: [...chosen.batches, 'scale'] },
    another,
  )
  expect(outcome).toBe('conflicting')
  expect(selectedVersion(item)).toBeUndefined()
  expect(item.resolution?.reason).toBe(chosen.resolution?.reason)
  for (const [batch, kind] of [
    ['spans', 'text'],
    ['logs', 'text'],
    ['scale', 'missing'],
  ]) {
    const route = getRoute(sample, execution + '/batches/' + batch + '/steps/span-read-1', [item])
    if (route.page !== 'trace') throw new Error('Missing call evidence')
    expect(route.evidence?.trace.calls[0]?.result.kind).toBe(kind)
  }
})

function importBatch(workspace: Workspace, example: string) {
  const selection = { ...selected, example }
  const preview = fixture.preview(selection, workspace)
  const result = stage(selection, workspace, preview.count, {})
  if (result.kind !== 'ready') throw new Error('Missing executions')
  return result.workspace
}

it.each([
  ['spans', 'logs'],
  ['logs', 'spans'],
])('links the original step and each batch after %s then %s', (first, second) => {
  const original = importBatch(empty, first)
  const combined = importBatch(original, second)
  const { items } = importBatch(combined, 'scale')
  const old = getRoute(sample, execution + '/steps/span-read-1', items)
  if (old.page !== 'trace') throw new Error('Original link lost')
  expect(old.evidence?.trace.answer).toBe(original.items[2]?.trace.answer)
  for (const [batch, reading] of [
    ['spans', 13],
    ['logs', 17],
    ['scale', 13],
  ]) {
    const link = execution + '/batches/' + batch
    for (const suffix of ['', '/steps/span-read-1']) {
      const route = getRoute(sample, link + suffix, items)
      expect(route.page).toBe('trace')
      if (route.page !== 'trace') throw new Error('Batch link lost')
      expect(route.evidence?.trace.answer).toContain(reading + ' MWh')
      expect(route.step?.callId).toBe(suffix ? 'read-1' : undefined)
    }
  }
  for (const tail of [
    'unknown',
    'logs/more',
    'logs/steps/absent',
    'logs/steps/',
    'logs/steps/span-read-1/extra',
    '%zz',
  ]) {
    expect(getRoute(sample, execution + '/batches/' + tail, items)).toEqual({ page: 'unavailable' })
  }
})

it('applies reserved replay state through the adapter only when confirmed', async () => {
  const rows = { ...selected, example: 'rows' }
  const preview = fixture.preview(rows, empty)
  if (preview.kind !== 'map') throw new Error('Missing picker')
  const mapping = { ...preview.mapping, response: '/result/text', input: '/messages/1/content' }
  const saved = stage(rows, empty, preview.count, { mapping, confirmed: true })
  if (saved.kind !== 'ready') throw new Error('Missing saved mapping')
  const workspace = fixture.confirm(rows, empty, saved)
  const selection = { ...selected, example: 'spans', role: 'test' } as const
  const validate = (current: Workspace) =>
    fixture.validate(selection, current, {}, new AbortController().signal)
  const result = await validate(workspace)
  if (result.kind !== 'aggregate') throw new Error('Expected counts only')
  const next = fixture.confirm(selection, workspace, result)
  expect(next.items).toBe(workspace.items)
  expect(fixture.preview(rows, next)).toMatchObject({ kind: 'map', version: 1, mapping })
  const [unconfirmed, confirmed] = await Promise.all([validate(workspace), validate(next)])
  expect(unconfirmed).toMatchObject({ kind: 'aggregate', summary: { new: 6, unchanged: 0 } })
  expect(confirmed).toEqual({
    kind: 'aggregate',
    summary: { new: 0, unchanged: 6, enriched: 0, conflicting: 0 },
  })
})

it('keeps each original cost when a later batch contradicts an enriched execution', () => {
  const enriched = importBatch(importBatch(empty, 'spans'), 'logs').items[1]!
  const other = createMeterRun({ ...selected, example: 'scale' }, 2)
  other.trace.answer = 'A different reading.'
  const { item } = compareItems({ ...enriched, batches: [...enriched.batches, 'scale'] }, other)
  for (const [batch, cost] of [
    ['spans', null],
    ['logs', '$0.0032 reported'],
    ['scale', null],
  ]) {
    const link = '#/items/grid%2Frun-002/batches/' + batch + '/steps/span-read-2'
    const route = getRoute(sample, link, [item])
    if (route.page !== 'trace') throw new Error('Missing original batch')
    expect(route.evidence?.trace.cost).toBe(cost)
  }
})

it('keeps an original step cost separate from a later reported cost', () => {
  const first = importBatch(empty, 'spans')
  const run = first.items[1]!
  const link = evidenceLink(run, 'span-read-2')
  const { items } = importBatch(first, 'logs')
  const earlier = getRoute(sample, link, items)
  const current = getRoute(sample, itemLink(run.trace.id), items)
  if (earlier.page !== 'trace' || current.page !== 'trace' || !current.evidence)
    throw new Error('Missing execution')
  expect(earlier.evidence?.trace.cost).toBeNull()
  expect(current.evidence.trace.cost).toBe('$0.0032 reported')
  const latest = evidenceLink({ ...current.item, ...current.evidence }, 'span-read-2')
  expect(getRoute(sample, latest, items)).toMatchObject({
    page: 'trace',
    evidence: { trace: { cost: '$0.0032 reported' } },
  })
})
