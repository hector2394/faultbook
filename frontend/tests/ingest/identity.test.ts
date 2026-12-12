import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { ImportRequest, Mapping, Selection, Workspace } from '@/ingest/display'
import { fixture } from '@/ingest/fixture'
import { getRoute, itemLink } from '@/layout/navigation'
import { sample } from '@/fixtures/sample'
import { groupInputs } from '@/items/inputs'
import { itemSignals } from '@/items/useItems'

const empty: Workspace = { items: [], mappings: new Map() }
const selection: Selection = { example: 'rows', source: 'grid', role: 'development' }
const plan = fixture.preview(selection, empty)
if (plan.kind !== 'map') throw new Error('Expected the picker')
const mapped = { ...plan.mapping, response: '/result/text' }
const anonymous = { ...mapped, executionId: '' }

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

async function run(
  workspace: Workspace,
  mapping: Mapping,
  example = 'rows',
  decisions?: ImportRequest['decisions'],
) {
  const job = fixture.validate(
    { ...selection, example },
    workspace,
    { mapping, decisions, confirmed: true, reviewed: true, corrected: example === 'late' },
    new AbortController().signal,
  )
  await vi.runAllTimersAsync()
  return job
}

async function ingest(...args: Parameters<typeof run>) {
  const result = await run(...args)
  expect(result.kind).toBe('ready')
  if (result.kind !== 'ready') throw new Error('Unexpected match for the same file')
  return result
}

it.each([
  [mapped, anonymous],
  [anonymous, mapped],
])(
  'keeps the original execution links when changing ID mapping in one file (%#)',
  async (before, after) => {
    const first = await ingest(empty, before)
    const ids = first.workspace.items.map((item) => item.trace.id)
    const next = await ingest(first.workspace, after)
    expect(next.workspace.items.map((item) => item.trace.id)).toEqual(ids)
    expect(next.summary.new).toBe(0)
    expect(next.workspace.items[0]?.projection?.producerId).toBe('90071992547409931234')
    const other = await ingest(next.workspace, mapped, 'changed')
    expect(other.workspace.items.map((item) => item.trace.id)).toEqual(ids)
    const replay = await ingest(other.workspace, before)
    expect(replay.summary.unchanged).toBe(3)
    expect(replay.workspace.items).toEqual(other.workspace.items)
  },
)

it('compares changed evidence on the same row even if a stale separate decision is supplied', async () => {
  const first = await ingest(empty, mapped)
  const next = await ingest(first.workspace, { ...anonymous, evidence: '' }, 'rows', {
    'grid/rows-row-1': 'separate',
  })
  expect(next.workspace.items).toHaveLength(3)
  expect(next.summary.conflicting).toBe(1)
  const link = itemLink(first.workspace.items[0]!.trace.id, 'span-lookup')
  const route = getRoute(sample, link, next.workspace.items)
  if (route.page !== 'trace') throw new Error('Lost original step')
  expect(route.step?.callId).toBe('lookup')
})

it('remembers mixed cross-file decisions when producer IDs are restored', async () => {
  const first = await ingest(empty, mapped)
  const matches = await run(first.workspace, anonymous, 'changed')
  if (matches.kind !== 'matches') throw new Error('Missing cross-file review')
  const decisions = Object.fromEntries(
    matches.matches.map(({ id, candidates }, i) => [id, i === 0 ? 'separate' : candidates[0]!]),
  )
  const reviewed = await ingest(first.workspace, anonymous, 'changed', decisions)
  const next = await ingest(reviewed.workspace, { ...mapped, metadata: '/meta/cached' }, 'changed')
  expect(next.workspace.items).toHaveLength(4)
  expect(
    next.workspace.items.find((item) => item.trace.id === 'grid/changed-row-1')?.metadata,
  ).toBe('false')
  expect(next.workspace.items[0]?.metadata).toBe('{"cached":false}')
  expect(next.workspace.items[0]?.batches).toEqual(['rows'])
})

it.each([
  [mapped.inputId, '/messages/1/content', 6],
  ['', '/messages/1/content', 0],
  [mapped.inputId, '/messages', 0],
] as const)(
  'checks repeated input IDs independently of run decisions (%#)',
  async (inputId, input, flagged) => {
    const first = await ingest(empty, { ...mapped, inputId })
    const other = { ...anonymous, inputId, input }
    const review = await run(first.workspace, other, 'changed')
    if (review.kind !== 'matches') throw new Error('Expected cross-file matches')
    const decisions = Object.fromEntries(review.matches.map(({ id }) => [id, 'separate']))
    const second = await ingest(first.workspace, other, 'changed', decisions)
    const { items } = second.workspace
    expect(new Set(items.map((item) => item.trace.id)).size).toBe(6)
    const groups = groupInputs(items)
    const warnings = items.filter((item) => itemSignals(item, groups).includes('Input ID conflict'))
    expect(warnings).toHaveLength(flagged)
    const originalGroups = groupInputs(first.workspace.items)
    expect(
      first.workspace.items.some((item) =>
        itemSignals(item, originalGroups).includes('Input ID conflict'),
      ),
    ).toBe(false)
  },
)

it('uses the complete selected input to identify groups across sources and different producer IDs', async () => {
  const first = await ingest(empty, mapped)
  async function other(input: string) {
    const job = fixture.validate(
      { ...selection, source: 'harbor' },
      first.workspace,
      { mapping: { ...mapped, input, inputId: '/input/id' }, confirmed: true },
      new AbortController().signal,
    )
    await vi.runAllTimersAsync()
    const result = await job
    if (result.kind !== 'ready') throw new Error('Second source failed')
    return result.workspace.items.at(-3)!
  }
  const original = first.workspace.items[0]!
  const complete = await other('/messages')
  const promptOnly = await other('/messages/1/content')
  expect(complete.trace.inputId).not.toBe(original.trace.inputId)
  expect(complete.trace.id).not.toBe(original.trace.id)
  expect(complete.inputGroupId).toBe(original.inputGroupId)
  expect(promptOnly.inputGroupId).not.toBe(original.inputGroupId)
})

it('clears only the corrected input disagreement and keeps the separate executions', async () => {
  const first = await ingest(empty, mapped)
  const shortened = { ...anonymous, input: '/messages/1/content' }
  const pending = await run(first.workspace, shortened, 'changed')
  if (pending.kind !== 'matches') throw new Error('Missing candidates')
  const separate = Object.fromEntries(pending.matches.map(({ id }) => [id, 'separate']))
  const imported = await ingest(first.workspace, shortened, 'changed', separate)
  const before = imported.workspace.items
  expect(groupInputs(before).reviews.size).toBe(6)
  const corrected = await ingest(imported.workspace, anonymous, 'changed')
  const next = corrected.workspace.items
  expect(next.map((item) => item.trace.id)).toEqual(before.map((item) => item.trace.id))
  const pendingGroups = groupInputs(next)
  expect(pendingGroups.reviews.size).toBe(6)
  for (const run of next) {
    expect(pendingGroups.forItem(run)).toBeUndefined()
    expect(pendingGroups.reviews.get(run.trace.id)).toHaveLength(2)
  }
  const choices = next.map((item) => {
    if (!item.projection || !item.revisions) return item
    const version =
      item.trace.id === 'grid/changed-row-1' ? item.projection.version : item.revisions[0]!.version
    return {
      ...item,
      resolution: { choice: { kind: 'mapping' as const, version }, reason: 'Checked both inputs.' },
    }
  })
  const groups = groupInputs(choices)
  expect(groups.forItem(choices[0]!)?.runs).toBe(2)
  expect(groups.reviews.size).toBe(4)
  expect(groups.forItem(choices[1]!)).toBeUndefined()
})

it('keeps unresolved explicit IDs in review without duplicating runs or counting provisional IDs', async () => {
  const first = await ingest(empty, mapped)
  const prompt = { ...anonymous, input: '/messages/1/content' }
  const remap = await ingest(first.workspace, { ...prompt, inputId: '' })
  expect(groupInputs(remap.workspace.items).reviews.size).toBe(0)
  const matches = await run(remap.workspace, prompt, 'changed')
  if (matches.kind !== 'matches') throw new Error('Missing candidates')
  const decisions = Object.fromEntries(matches.matches.map(({ id }) => [id, 'separate']))
  const separate = await ingest(remap.workspace, prompt, 'changed', decisions)
  const groups = groupInputs(separate.workspace.items)
  expect(groups.reviews.size).toBe(6)
  expect(groups.reviews.get('grid/changed-row-1')?.map((row) => row.trace.id)).toEqual([
    'grid/90071992547409931234',
    'grid/changed-row-1',
  ])
})

it.each([
  ['rows', 'changed'],
  ['changed', 'rows'],
])('reviews shared producer IDs after remapping %s then %s', async (first, second) => {
  const initial = await ingest(empty, anonymous)
  const pending = await run(initial.workspace, anonymous, 'changed')
  if (pending.kind !== 'matches') throw new Error('Expected anonymous matches')
  const separate = Object.fromEntries(pending.matches.map(({ id }) => [id, 'separate']))
  const both = await ingest(initial.workspace, anonymous, 'changed', separate)
  const remapped = await ingest(both.workspace, mapped, first)
  const restored = await ingest(remapped.workspace, mapped, second)
  const review = await run(restored.workspace, mapped, 'late')
  expect(review.kind).toBe('matches')
  if (review.kind !== 'matches') throw new Error('Expected ambiguous producer IDs')
  expect(review.matches.map((match) => match.candidates)).toEqual(
    [1, 2, 3].map((i) => [`grid/rows-row-${i}`, `grid/changed-row-${i}`]),
  )
  const decisions = Object.fromEntries(
    review.matches.map(({ id, candidates }, i) => [id, i === 2 ? 'separate' : candidates[i]!]),
  )
  const result = await ingest(restored.workspace, mapped, 'late', decisions)
  expect(result.summary.new).toBe(401)
  const linked = result.workspace.items.filter((item) => item.batches.includes('late'))
  expect(linked.slice(0, 2).map((item) => item.trace.id)).toEqual([
    'grid/rows-row-1',
    'grid/changed-row-2',
  ])
  expect(new Set(result.workspace.items.map((item) => item.trace.id)).size).toBe(407)
  const replay = await ingest(result.workspace, mapped, 'late')
  expect(replay.summary.unchanged).toBe(403)
  expect(replay.workspace.items).toEqual(result.workspace.items)
})

it('keeps a third run separate when the producer ID already names the first run', async () => {
  const first = await ingest(empty, mapped)
  const pending = await run(first.workspace, anonymous, 'changed')
  if (pending.kind !== 'matches') throw new Error('Expected anonymous matches')
  const separate = Object.fromEntries(pending.matches.map(({ id }) => [id, 'separate']))
  const both = await ingest(first.workspace, anonymous, 'changed', separate)
  const restored = await ingest(both.workspace, mapped, 'changed')
  const review = await run(restored.workspace, mapped, 'late')
  if (review.kind !== 'matches') throw new Error('Expected ambiguous producer IDs')
  const decisions = Object.fromEntries(review.matches.map(({ id }) => [id, 'separate']))
  const result = await ingest(restored.workspace, mapped, 'late', decisions)
  expect(result.summary.new).toBe(403)
  expect(result.workspace.items.slice(0, 6)).toEqual(restored.workspace.items)
  expect(new Set(result.workspace.items.map((item) => item.trace.id)).size).toBe(409)
})
