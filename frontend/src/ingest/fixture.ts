import {
  needsConfirmation,
  type ImportRequest,
  type IngestAdapter,
  type MappingPreview,
  type Validation,
  type Selection,
  type Workspace,
} from './display'
import { checkPaths, previewRows } from './rows'
import { confirmAggregate, fileKey } from './receipts'
import { emptySummary, stage } from './staging'
import { logRuns } from './traces'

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

function simulateDelay(signal: AbortSignal) {
  signal.throwIfAborted()
  return new Promise<void>((resolve, reject) => {
    function cancel() {
      clearTimeout(timer)
      reject(signal.reason)
    }
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', cancel)
      resolve()
    }, simulationDelayMs)
    signal.addEventListener('abort', cancel, { once: true })
  })
}

function reservedSummary(
  selection: Selection,
  workspace: Workspace,
  count: number,
  late: boolean,
): Validation {
  if (late)
    return {
      kind: 'failed',
      message: '1 missing field. Use the corrected example and retry.',
      correction: true,
    }
  const replay = workspace.aggregateRoles?.has(fileKey(selection))
  const summary = emptySummary()
  summary[replay ? 'unchanged' : 'new'] = count
  return { kind: 'aggregate', summary }
}

function checkMapping(
  plan: MappingPreview,
  request: ImportRequest,
  late: boolean,
): Validation | undefined {
  if (!request.mapping || needsConfirmation(plan, request))
    return { kind: 'failed', message: 'Confirm the response and review any changed fields.' }
  const message = checkPaths(request.mapping, plan)
  if (message) return { kind: 'failed', message }
  if (late)
    return {
      kind: 'failed',
      message: `Line ${plan.count} · ${request.mapping.response} is absent. Restore the field and retry all ${plan.count} lines.`,
      correction: true,
    }
}

export const fixture: IngestAdapter = {
  examples,
  sources: ['grid', 'harbor'],
  preview,
  confirm(selection, workspace, result) {
    return result.kind === 'ready' ? result.workspace : confirmAggregate(workspace, selection)
  },
  async validate(selection, workspace, request, signal) {
    await simulateDelay(signal)
    signal.throwIfAborted()
    const plan = preview(selection, workspace)
    const late = selection.example === 'late' && !request.corrected
    if (plan.kind === 'aggregate') return reservedSummary(selection, workspace, plan.count, late)
    if (plan.kind === 'direct') return stage(selection, workspace, plan.count, {})
    return checkMapping(plan, request, late) ?? stage(selection, workspace, plan.count, request)
  },
}
