import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { hasConflict, type Selection, type Workspace } from '@/ingest/display'
import { fixture } from '@/ingest/fixture'
import { getRoute, itemLink } from '@/layout/navigation'
import { sample } from '@/fixtures/sample'

const empty: Workspace = { items: [], mappings: new Map() }
const choice: Selection = { example: 'spans', source: 'grid', role: 'development' }

beforeEach(() => vi.useFakeTimers())
afterEach(() => vi.useRealTimers())

async function simulate(
  selection: Selection,
  workspace = empty,
  request: Parameters<typeof fixture.validate>[2] = {},
) {
  const job = fixture.validate(selection, workspace, request, new AbortController().signal)
  await vi.runAllTimersAsync()
  return job
}

async function imported(
  selection: Selection,
  workspace = empty,
  request: Parameters<typeof fixture.validate>[2] = {},
) {
  const response = await simulate(selection, workspace, request)
  if (response.kind !== 'ready') throw new Error('Expected development executions')
  return response
}

function preview(workspace = empty, source = 'grid') {
  const result = fixture.preview({ ...choice, example: 'rows', source }, workspace)
  if (result.kind !== 'map') throw new Error('Missing field picker')
  return result
}

describe('simulation boundary', () => {
  it('keeps wrapper spans out of calls, reruns separate and evidence links exact', async () => {
    const { workspace } = await imported(choice)
    const [first, second] = workspace.items
    if (!first || !second) throw new Error('Missing paired executions')
    expect(first.trace.id).not.toBe(second.trace.id)
    expect(first.trace.inputId).toBe(second.trace.inputId)
    expect(first.trace.answer).toBe(second.trace.answer)
    expect(first.spans.filter((span) => span.callId)).toHaveLength(first.trace.calls.length)
    expect(first.spans.find((span) => span.name.includes('merged'))?.callId).toBeUndefined()
    const link = itemLink(first.trace.id, 'span-read-2')
    const route = getRoute(sample, link, workspace.items)
    if (route.page !== 'trace') throw new Error('No trace')
    expect(route.step?.callId).toBe(first.trace.calls[1]?.id)
    expect(getRoute(sample, link + '/more', workspace.items)).toEqual({ page: 'unavailable' })
    expect(getRoute(sample, itemLink(first.trace.id, 'unknown'), workspace.items)).toEqual({
      page: 'unavailable',
    })
    expect(getRoute(sample, itemLink(first.trace.id), [])).toEqual({ page: 'unavailable' })
    expect(JSON.stringify(workspace.items)).not.toMatch(/prediction|verdict|review|judge/i)
    expect(empty.items).toHaveLength(0)
  })

  it('recognizes replay, enrichment, contradiction and another source without duplicating runs', async () => {
    const first = await imported(choice)
    const logs = await imported({ ...choice, example: 'logs' }, first.workspace)
    expect(logs.summary).toEqual({ new: 1, enriched: 1, unchanged: 1, conflicting: 1 })
    expect(first.workspace.items[1]?.trace.cost).toBeNull()
    expect(logs.workspace.items[1]?.trace.cost).toContain('reported')
    const disputed = logs.workspace.items[2]!
    expect(hasConflict(disputed)).toBe(true)
    expect(
      disputed.batchHistory?.versions.find(({ batch }) => batch === 'logs')?.trace.answer,
    ).toContain('17 MWh')
    const replay = await imported(choice, logs.workspace)
    expect(replay.summary.unchanged).toBe(6)
    expect(replay.workspace.items).toHaveLength(7)
    const other = await imported({ ...choice, source: 'harbor' }, replay.workspace)
    expect(new Set(other.workspace.items.map((item) => item.trace.id)).size).toBe(13)
  })

  it('cancels a pending check before producing any workspace', async () => {
    const controller = new AbortController()
    const job = fixture.validate(choice, empty, {}, controller.signal)
    controller.abort()
    await expect(job).rejects.toMatchObject({ name: 'AbortError' })
    expect(empty.items).toEqual([])
    expect(empty.mappings.size).toBe(0)
  })

  it.each(['test', 'audit'] as const)(
    'returns counts and safe errors only for %s',
    async (role) => {
      const restricted = { ...choice, role, example: 'late' }
      expect(fixture.preview(restricted, empty)).toEqual({ kind: 'aggregate', count: 403 })
      const failed = await simulate(restricted)
      expect(failed.kind).toBe('failed')
      expect(JSON.stringify(failed)).not.toMatch(/line|\/|[0-9]{2,}|pointer|path|workspace/i)
      const corrected = await simulate(restricted, empty, { corrected: true })
      expect(Object.keys(corrected).sort()).toEqual(['kind', 'summary'])
    },
  )
})

describe('ordinary JSONL examples', () => {
  const mapping = { ...preview().mapping, response: '/result/text' }
  const selection = { ...choice, example: 'rows' }
  it('keeps confirmed answers apart from references and missing results, and preserves IDs', async () => {
    expect((await simulate(selection, empty, { mapping })).kind).toBe('failed')
    const wrong = { ...mapping, response: '/output', reference: '/result/text' }
    expect(await simulate(selection, empty, { mapping: wrong, confirmed: true })).toMatchObject({
      kind: 'failed',
      message: expect.stringContaining('reference'),
    })
    const { workspace } = await imported(selection, empty, { mapping, confirmed: true })
    const [first, failed, missing] = workspace.items
    expect(first?.trace.id).toBe('grid/90071992547409931234')
    expect(first?.trace.inputId).toBe('grid/90071992547409931233')
    expect(first?.trace.question).toContain('System')
    expect(first?.trace.answer).toContain('12 MW')
    expect(first?.reference).toContain('14 MW')
    expect(failed?.error).toBeTruthy()
    expect(missing?.trace.answer).toBeNull()
    expect(missing?.reference).toBeTruthy()
    expect(preview(workspace).mapping).toEqual(mapping)
    expect(preview(workspace, 'harbor').mapping.response).toBe('')
    expect(
      (
        await simulate({ ...selection, example: 'changed' }, workspace, {
          mapping,
          confirmed: true,
        })
      ).kind,
    ).toBe('failed')
  })

  it('keeps optional paths unmapped and distinguishes dotted keys from nested tokens', async () => {
    const paths = {
      ...mapping,
      input: '/messages/1/content',
      inputId: '/input/id',
      metadata: '',
      reference: '',
      evidence: '',
    }
    const { workspace } = await imported(selection, empty, { mapping: paths, confirmed: true })
    const [first] = workspace.items
    expect(first?.trace.question).not.toContain('System')
    expect(first?.trace.inputId).toBe('grid/pier')
    expect(first?.trace.calls).toEqual([])
    expect(first?.reference).toBeUndefined()
    expect(first?.metadata).toBeUndefined()
  })

  it('stages nothing after a late failure, then accepts the corrected file once', async () => {
    const late = { ...selection, example: 'late' }
    const request = { mapping, confirmed: true }
    expect(await simulate(late, empty, request)).toMatchObject({ kind: 'failed', correction: true })
    expect(empty.mappings.size).toBe(0)
    const fixed = await imported(late, empty, { ...request, corrected: true })
    expect(fixed.workspace.items).toHaveLength(403)
    expect(
      (await imported(late, fixed.workspace, { ...request, corrected: true })).summary.unchanged,
    ).toBe(403)
  })
})

it('does not imply OTLP model or wrapper spans for ordinary rows without tool evidence', async () => {
  const mapping = { ...preview().mapping, response: '/result/text' }
  const { workspace } = await imported({ ...choice, example: 'rows' }, empty, {
    confirmed: true,
    mapping,
  })
  expect(workspace.items[0]?.spans.map((span) => span.callId)).toEqual(['lookup'])
  expect(workspace.items[1]?.spans).toEqual([])
})

it('preserves the source of each conflicting answer in either import order', async () => {
  const logs = { ...choice, example: 'logs' }
  const scale = { ...choice, example: 'scale' }
  for (const [a, b, c] of [
    [choice, scale, logs],
    [logs, choice, scale],
  ] as const) {
    const first = await imported(a)
    const second = await imported(b, first.workspace)
    const last = await imported(c, second.workspace)
    const conflict = last.workspace.items.find(hasConflict)
    expect(
      conflict?.batchHistory?.versions.map(({ batch, trace }) => [batch, trace.answer]),
    ).toEqual(
      [a, b, c].map(({ example }) => [
        example,
        example === 'logs' ? 'Ridge 3 produced 17 MWh.' : 'Ridge 3 produced 13 MWh.',
      ]),
    )
  }
})

it('keeps 10,000 synthetic executions distinct across ten sources and replays one batch', async () => {
  let workspace = empty
  for (let i = 0; i < 10; i++) {
    const response = await imported({ ...choice, source: 'set-' + i, example: 'scale' }, workspace)
    workspace = response.workspace
    expect(response.summary.new).toBe(1000)
  }
  expect(new Set(workspace.items.map((row) => row.trace.id)).size).toBe(10000)
  const replay = await imported({ ...choice, source: 'set-0', example: 'scale' }, workspace)
  expect(replay.summary.unchanged).toBe(1000)
  expect(replay.workspace.items).toHaveLength(10000)
})

describe('reviewing overlapping JSONL examples', () => {
  const rows = { ...choice, example: 'rows' }
  const extended = { ...choice, example: 'changed' }
  const mapping = { ...preview().mapping, response: '/result/text' }
  const request = { mapping, confirmed: true, reviewed: true }
  const anonymous = { ...request, mapping: { ...mapping, executionId: '' } }

  it('compares the new projection and retains prior evidence even when answers agree', async () => {
    const first = await imported(rows, empty, request)
    const edited = { ...request, mapping: { ...mapping, inputId: '/input/id' } }
    const next = await imported(rows, first.workspace, edited)
    expect(next.summary.conflicting).toBe(3)
    expect(next.workspace.items[0]?.trace.inputId).toBe('grid/pier')
    expect(next.workspace.items[0]?.revisions?.[0]).toMatchObject({
      batch: 'rows',
      version: 1,
      values: { 'Input ID': 'grid/90071992547409931233' },
    })
    expect(first.workspace.items[0]?.trace.inputId).toBe('grid/90071992547409931233')
    const replay = await imported(rows, next.workspace, edited)
    expect(replay.summary.unchanged).toBe(3)
    expect(replay.workspace.items).toEqual(next.workspace.items)
    const change = {
      ...edited.mapping,
      input: '/messages/1/content',
      evidence: '',
      reference: '',
      metadata: '',
    }
    const last = await imported(rows, next.workspace, { ...request, mapping: change })
    expect(last.workspace.items[0]?.trace.calls).toEqual([])
    expect(last.workspace.items[0]?.trace.question).not.toContain('System')
    const history = last.workspace.items[0]?.revisions
    expect(history).toHaveLength(2)
    expect(history?.[1]?.values).toMatchObject({
      'Ordered evidence': expect.stringContaining('read_meter'),
      Reference: expect.stringContaining('14 MW'),
      Input: expect.stringContaining('System'),
      Metadata: '{"cached":false}',
    })
    expect(preview(last.workspace).version).toBe(3)
  })

  it('shows only the type and path of new nested fields and requires the two outcome paths', () => {
    const plan = fixture.preview(extended, empty)
    if (plan.kind !== 'map') throw new Error('Missing mapping')
    expect(
      plan.fields
        .filter((field) => field.added)
        .map(({ pointer, value, choices }) => [pointer, value, choices]),
    ).toEqual([
      ['/messages/1/channel', 'String', []],
      ['/meta/region', 'String', []],
    ])
    expect(plan.required).toEqual(expect.arrayContaining(['input', 'response', 'error', 'missing']))
    expect(preview().fields.some((field) => field.added)).toBe(false)
  })

  it.each([
    [anonymous, anonymous],
    [request, anonymous],
    [anonymous, request],
  ])(
    'waits for each possible match, remembers mixed decisions and isolates sources (%#)',
    async (before, after) => {
      const first = await imported(rows, empty, before)
      const pending = await simulate(extended, first.workspace, after)
      expect(pending.kind).toBe('matches')
      if (pending.kind !== 'matches') throw new Error('Missing review')
      expect(pending.matches).toHaveLength(3)
      expect(pending).not.toHaveProperty('workspace')
      const decisions = Object.fromEntries(
        pending.matches.map(({ id, candidates }, i) => [id, i === 1 ? 'separate' : candidates[0]!]),
      )
      const invalid = { ...decisions, [pending.matches[0]!.id]: 'another-source' }
      expect(
        (await simulate(extended, first.workspace, { ...after, decisions: invalid })).kind,
      ).toBe('matches')
      const reviewed = await imported(extended, first.workspace, { ...after, decisions })
      expect(first.workspace.items).toHaveLength(3)
      expect(reviewed.workspace.items).toHaveLength(4)
      expect(reviewed.workspace.items[0]?.batches).toEqual(['rows', 'changed'])
      expect(reviewed.workspace.items[1]?.batches).toEqual(['rows'])
      const again = await imported(extended, reviewed.workspace, after)
      expect(again.summary.unchanged).toBe(3)
      expect(again.workspace.items).toHaveLength(4)
      const other = await imported({ ...extended, source: 'harbor' }, first.workspace, after)
      expect(other.summary.new).toBe(3)
    },
  )
})
