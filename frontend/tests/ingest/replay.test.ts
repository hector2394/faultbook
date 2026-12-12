import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import {
  hasConflict,
  type ImportRequest,
  type Mapping,
  type Selection,
  type Workspace,
} from '@/ingest/display'
import { fixture } from '@/ingest/fixture'
import { sample } from '@/fixtures/sample'
import { evidenceLink, getRoute, itemLink } from '@/layout/navigation'

const empty: Workspace = { items: [], mappings: new Map() }
const selection: Selection = { example: 'rows', source: 'grid', role: 'development' }
const plan = fixture.preview(selection, empty)
if (plan.kind !== 'map') throw new Error('Missing example mapping')
const original = { ...plan.mapping, response: '/result/text' }
const remapped = { ...original, inputId: '/input/id', evidence: '' }

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

async function simulate(
  workspace = empty,
  mapping: Mapping = original,
  choice = selection,
  request: ImportRequest = {},
) {
  const job = fixture.validate(
    choice,
    workspace,
    { mapping, confirmed: true, reviewed: true, ...request },
    new AbortController().signal,
  )
  await vi.runAllTimersAsync()
  return job
}

async function ingest(...args: Parameters<typeof simulate>) {
  const result = await simulate(...args)
  if (result.kind !== 'ready') throw new Error('Expected completed import')
  return result
}

it('replaying an earlier file and mapping leaves both versions and the saved mapping intact', async () => {
  const first = await ingest()
  const second = await ingest(first.workspace, remapped)
  const replay = await ingest(second.workspace, original)
  expect(replay.summary).toEqual({ new: 0, unchanged: 3, conflicting: 0, enriched: 0 })
  expect(replay.workspace).toEqual(second.workspace)
  const anotherFile = await ingest(second.workspace, original, { ...selection, example: 'changed' })
  expect(anotherFile.workspace.items[0]?.batches).toContain('changed')
  const other = await ingest(second.workspace, original, { ...selection, source: 'harbor' })
  expect(other.summary.new).toBe(3)
})

it('compares paths by field even if the caller changes the object key order', async () => {
  const first = await ingest()
  const reordered = Object.fromEntries(Object.entries(original).reverse()) as Mapping
  const replay = await ingest(first.workspace, reordered)
  expect(replay.workspace).toEqual(first.workspace)
  const extended = await ingest(first.workspace, reordered, { ...selection, example: 'changed' })
  expect(extended.workspace.mappings.get('grid')?.version).toBe(1)
})

it.each(['rows', 'spans', 'logs'])(
  'keeps both sampling roles for %s without changing evidence',
  async (example) => {
    const first = await ingest(empty, original, { ...selection, example })
    const next = await ingest(first.workspace, original, {
      ...selection,
      example,
      role: 'challenge',
    })
    const replay = await ingest(next.workspace, original, {
      ...selection,
      example,
      role: 'challenge',
    })
    expect(next.workspace.items[0]?.roles[example]).toEqual(['development', 'challenge'])
    expect(first.workspace.items[0]?.roles[example]).toEqual(['development'])
    expect(next.summary.unchanged).toBe(first.workspace.items.length)
    expect(replay.workspace).toEqual(next.workspace)
    expect(next.workspace.items[0]?.trace).toEqual(first.workspace.items[0]?.trace)
  },
)

it.each([
  ['input', '/input'],
  ['inputId', '/missing'],
  ['executionId', '/run/id~'],
  ['error', '/no-such-field'],
  ['missing', '/meta/cached'],
  ['reference', '/calls'],
  ['evidence', '/messages/1/channel'],
  ['metadata', '/meta/region'],
  ['response', '/result'],
  ['extra', '/result/text'],
])('rejects a path outside the picker for %s', async (field, pointer) => {
  const result = await simulate(
    empty,
    { ...original, [field]: pointer },
    { ...selection, example: 'changed' },
  )
  expect(result.kind).toBe('failed')
  expect(result).not.toHaveProperty('workspace')
  expect(empty.mappings.size).toBe(0)
})

it('suggests the right anonymous matches even when display text is identical', async () => {
  const anonymous = { ...original, executionId: '' }
  const { workspace } = await ingest(empty, anonymous)
  for (const item of workspace.items) item.trace.question = 'Same display text'
  const next = await simulate(
    workspace,
    { ...anonymous, input: '/messages/1/content' },
    { ...selection, example: 'changed' },
  )
  expect(next.kind).toBe('matches')
  if (next.kind !== 'matches') throw new Error('Missing matches')
  expect(next.matches.map((match) => match.candidates)).toEqual(
    workspace.items.map((item) => [item.trace.id]),
  )
})

it('retains the original structured evidence and exact step link even when mapping removes calls', async () => {
  const first = await ingest()
  const source = first.workspace.items[0]!
  const link = itemLink(source.trace.id, source.spans[0]!.id)
  const second = await ingest(first.workspace, remapped)
  const route = getRoute(sample, link, second.workspace.items)
  expect(route.page).toBe('trace')
  if (route.page !== 'trace') throw new Error('The previous evidence is missing')
  expect(route.step?.callId).toBe(source.trace.calls[0]?.id)
  expect(route.evidence?.trace.calls).toEqual(source.trace.calls)
  const missing = itemLink(source.trace.id, source.spans[0]!.id, 2)
  expect(getRoute(sample, missing, second.workspace.items)).toEqual({ page: 'unavailable' })
  expect(
    getRoute(sample, itemLink(source.trace.id, undefined, 99), second.workspace.items),
  ).toEqual({ page: 'unavailable' })
})

it('keeps links to each disputed version when calls are restored or unchanged', async () => {
  const first = await ingest()
  const second = await ingest(first.workspace, remapped)
  const id = first.workspace.items[0]!.trace.id
  const restored = await ingest(second.workspace, { ...remapped, evidence: '/calls' })
  const items = restored.workspace.items
  for (const [version, calls] of [
    [1, 1],
    [2, 0],
    [3, 1],
  ] as const) {
    const route = getRoute(sample, itemLink(id, undefined, version), items)
    if (route.page !== 'trace') throw new Error('Missing version ' + version)
    expect(route.evidence?.trace.calls).toHaveLength(calls)
  }
  const otherId = second.workspace.items[1]!.trace.id
  const prior = getRoute(sample, itemLink(otherId, undefined, 2), items)
  expect(prior.page).toBe('trace')
})

it('keeps step snapshots across successive enrichments, then a conflict and a replay', async () => {
  const first = await ingest(empty, { ...original, reference: '', metadata: '' })
  const second = await ingest(first.workspace, { ...original, metadata: '' })
  const third = await ingest(second.workspace, original)
  const snapshots = [first, second, third].map(({ workspace }) => workspace.items[0]!)
  const links = snapshots.map((row) => evidenceLink(row, 'span-lookup'))
  for (const { summary, workspace } of [second, third]) {
    expect(summary).toEqual({ new: 0, enriched: 3, conflicting: 0, unchanged: 0 })
    expect(workspace.items.some(hasConflict)).toBe(false)
    const latest = getRoute(sample, itemLink(snapshots[0]!.trace.id), workspace.items)
    if (latest.page !== 'trace') throw new Error('Missing latest execution')
    expect(latest.evidence?.reference).toContain('14 MW')
  }
  const conflict = await ingest(third.workspace, remapped)
  const replay = await ingest(conflict.workspace, original)
  for (const { workspace } of [third, conflict, replay]) {
    for (const [index, link] of links.entries()) {
      const route = getRoute(sample, link, workspace.items)
      if (route.page !== 'trace') throw new Error('Missing saved step')
      const saved = snapshots[index]!
      expect(route.step?.callId).toBe('lookup')
      expect(route.evidence?.projection?.version).toBe(saved.projection?.version)
      expect(route.evidence?.reference).toBe(saved.reference)
      expect(route.evidence?.metadata).toBe(saved.metadata)
    }
  }
})

it('does not redirect a missing original step to a later mapping that added calls', async () => {
  const first = await ingest(empty, { ...original, evidence: '' })
  const next = await ingest(first.workspace, original)
  const item = next.workspace.items[0]!
  const missing = itemLink(item.trace.id, 'span-lookup')
  expect(getRoute(sample, missing, next.workspace.items)).toEqual({ page: 'unavailable' })
  expect(getRoute(sample, evidenceLink(item, 'span-lookup'), next.workspace.items)).toMatchObject({
    page: 'trace',
    step: { callId: 'lookup' },
  })
})
