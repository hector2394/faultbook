import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { ImportRequest, Mapping, Selection, Workspace } from '@/ingest/display'
import { fixture } from '@/ingest/fixture'
import { getRoute, itemLink } from '@/layout/navigation'
import { sample } from '@/fixtures/sample'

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
    { mapping, decisions, confirmed: true, reviewed: true },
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
