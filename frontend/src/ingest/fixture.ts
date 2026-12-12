import type { ImportRequest, IngestAdapter, Selection, Summary, Workspace } from './display'
import { compareItems, possibleMatches } from './comparison'
import { checkPaths, projectRow, previewRows } from './rows'
import { createMeterRun, logRuns } from './traces'

const simulationDelayMs = 750
const examples = [
  {
    id: 'spans',
    name: 'spans.jsonl',
    reader: 'OTLP spans',
    count: 6,
    description: 'Compare two retries and inspect long traces.',
  },
  {
    id: 'logs',
    name: 'logs.jsonl',
    reader: 'OTLP logs',
    count: logRuns.length,
    description: 'Import after spans to compare overlapping runs.',
  },
  {
    id: 'rows',
    name: 'meters.jsonl',
    reader: 'JSONL',
    count: 3,
    description: 'Map nested messages, answers and failed runs.',
  },
  {
    id: 'changed',
    name: 'extended.jsonl',
    reader: 'JSONL',
    count: 3,
    description: 'Review new fields inside an array and an object.',
  },
  {
    id: 'late',
    name: 'late-error.jsonl',
    reader: 'JSONL',
    count: 403,
    description: 'Correct the last line and retry the whole file.',
  },
  {
    id: 'scale',
    name: 'fleet.json',
    reader: 'OTLP spans',
    count: 1000,
    description: 'Explore a larger batch of 1,000 executions.',
  },
]
const emptySummary = (): Summary => ({ new: 0, unchanged: 0, enriched: 0, conflicting: 0 })

function preview(selection: Selection, workspace: Workspace) {
  const example = examples.find(({ id }) => id === selection.example)
  if (!example) throw new Error('Unknown simulation.')
  const { count } = example
  if (selection.role === 'test' || selection.role === 'audit')
    return { kind: 'aggregate' as const, count }
  return example.reader === 'JSONL'
    ? previewRows(selection, workspace, count)
    : { kind: 'direct' as const, count }
}

function stage(selection: Selection, workspace: Workspace, count: number, request: ImportRequest) {
  const { mapping, decisions } = request
  const items = new Map(workspace.items.map((row) => [row.trace.id, row]))
  const mappings = new Map(workspace.mappings)
  const replays = new Map(workspace.replays)
  const saved = mappings.get(selection.source)
  const unchanged = saved && JSON.stringify(saved.mapping) === JSON.stringify(mapping)
  const version = unchanged ? saved.version : (saved?.version ?? 0) + 1
  const rows = Array.from({ length: count }, (_, i) => {
    if (mapping) return projectRow(selection, mapping, i + 1, version)
    const index = selection.example === 'logs' ? logRuns[i]! : i + 1
    return createMeterRun(selection, index)
  })
  if (mapping) {
    const matches = possibleMatches(rows, workspace, items)
    for (const { id, candidates } of matches) {
      const decision = decisions?.[id]
      if (decision === 'separate') continue
      if (!decision || !candidates.includes(decision)) return { kind: 'matches' as const, matches }
      replays.set(id, decision)
    }
    mappings.set(selection.source, { version, mapping })
  }
  const summary = emptySummary()
  for (const row of rows) {
    const id = replays.get(row.trace.id) ?? row.trace.id
    const previous = items.get(id)
    if (!previous) {
      summary.new++
      items.set(id, row)
    } else {
      const { item, outcome } = compareItems(previous, row)
      summary[outcome]++
      items.set(id, item)
    }
  }
  return {
    kind: 'ready' as const,
    summary,
    workspace: { items: [...items.values()], mappings, replays },
  }
}

export const fixture: IngestAdapter = {
  examples,
  sources: ['grid', 'harbor'],
  preview,
  async validate(selection, workspace, request, signal) {
    signal.throwIfAborted()
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, simulationDelayMs)
      signal.addEventListener(
        'abort',
        () => {
          clearTimeout(timer)
          reject(signal.reason)
        },
        { once: true },
      )
    })
    const plan = preview(selection, workspace)
    const late = selection.example === 'late' && !request.corrected
    if (plan.kind === 'aggregate') {
      if (late)
        return {
          kind: 'failed',
          message: '1 missing field. Use the corrected example and retry.',
          correction: true,
        }
      return { kind: 'aggregate', summary: { ...emptySummary(), new: plan.count } }
    }
    if (plan.kind === 'map') {
      if (
        !request.mapping ||
        !request.confirmed ||
        (plan.fields.some((field) => field.added) && !request.reviewed)
      )
        return { kind: 'failed', message: 'Confirm the response and review any changed fields.' }
      const message = checkPaths(request.mapping)
      if (message) return { kind: 'failed', message }
      if (late)
        return {
          kind: 'failed',
          message:
            'Line ' +
            plan.count +
            ' · ' +
            request.mapping.response +
            ' is absent. Restore the field and retry all ' +
            plan.count +
            ' lines.',
          correction: true,
        }
      return stage(selection, workspace, plan.count, request)
    }
    return stage(selection, workspace, plan.count, {})
  },
}
