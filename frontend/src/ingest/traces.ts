import type { ToolCall, ToolResult, Trace } from '@/model'
import type { Item, Selection, Span } from './display'

function readMeter(id: string, site: string, result: ToolResult, repeated = false): ToolCall {
  return {
    id,
    name: 'read_meter',
    arguments: { site, unit: 'MWh' },
    result,
    repeated,
    latencyMs: repeated ? 214 : 162,
  }
}

function buildCallSpans(calls: ToolCall[], parentId?: string): Span[] {
  return calls.map((call) => ({
    id: 'span-' + call.id,
    parentId,
    name: call.name,
    callId: call.id,
    detail: call.latencyMs + ' ms',
  }))
}

function buildSpanTree(calls: ToolCall[]): Span[] {
  return [
    { id: 'root', name: 'energy_agent', detail: 'Agent turn' },
    { id: 'model', parentId: 'root', name: 'plan_query', detail: 'Model request' },
    ...(calls.length
      ? [
          {
            id: 'group',
            parentId: 'root',
            name: 'execute_tool (merged)',
            detail: 'Structural wrapper only',
          },
        ]
      : []),
    ...buildCallSpans(calls, 'group'),
    { id: 'end', parentId: 'root', name: 'finish_turn', detail: 'End of execution' },
  ]
}

export function createItem(
  selection: Selection,
  trace: Trace,
  outcome: Item['outcome'],
  spans = buildCallSpans(trace.calls),
): Item {
  return {
    inputGroupId: trace.inputId,
    trace: {
      ...trace,
      id: selection.source + '/' + trace.id,
      inputId: selection.source + '/' + trace.inputId,
    },
    source: selection.source,
    batches: [selection.example],
    roles: { [selection.example]: [selection.role] },
    outcome,
    spans,
    modes: [],
  }
}

const pageCount = 80
const rowsPerPage = 24

function listMeterPages(index: number) {
  return Array.from({ length: pageCount }, (_, i): ToolCall => ({
    id: 'page-' + (i + 1),
    name: 'list_meters',
    arguments: { page: i + 1, cluster: index },
    latencyMs: 108 + i,
    result: {
      kind: 'rows',
      truncated: i === 0,
      rows: Array.from({ length: rowsPerPage }, (_, row) => ({
        meter: index + '-' + (rowsPerPage * i + row),
        reading: row + 12,
        unit: 'MWh',
      })),
    },
  }))
}

const error =
  'Meter lookup failed. The requested site was absent from the daily index.\nCheck the site code and retry with the regional index.\nUpstream detail: <b>site unavailable</b>.'

const scenarios = ['empty', 'retry', 'partial', 'missing', 'long', 'long', 'failed']
export const logRuns = [1, 2, 3, 7]

function retryEvidence(site: string, value: number, empty: boolean, logs: boolean) {
  const rows = empty ? [] : [{ value }]
  return {
    calls: [
      readMeter('read-1', site, { kind: 'error', message: error }),
      readMeter('read-2', site, { kind: 'rows', rows }, true),
    ],
    cost: empty ? '$0.0030 estimated' : logs ? '$0.0032 reported' : null,
    signals: ['Tool error', 'Repeated', ...(empty ? ['0 rows'] : [])],
  }
}

function longTrace(index: number) {
  const calls = listMeterPages(index)
  return {
    calls,
    question: 'Which meters reported in cluster ' + index + '?',
    answer: 'The index returned ' + calls.length + ' pages.',
    duration: '29.4 s',
    tokens: 34862,
    signals: ['Truncated', 'Above twice the median'],
  }
}

function meterEvidence(index: number, site: string, value: number, logs: boolean): Partial<Trace> {
  const read = (result: ToolResult) => readMeter('read-1', site, result)
  const scenario = scenarios[index - 1]
  switch (scenario) {
    case 'empty':
    case 'retry':
      return retryEvidence(site, value, scenario === 'empty', logs)
    case 'partial':
      return {
        calls: [read({ kind: 'text', text: '<em>Partial reading</em>', truncated: true })],
        signals: ['Truncated'],
        ...(logs ? { answer: site + ' produced 17 MWh.' } : {}),
      }
    case 'missing':
      return { calls: [read({ kind: 'missing' })], signals: ['No result'] }
    case 'long':
      return longTrace(index)
    default:
      return { calls: [read({ kind: 'rows', rows: [{ value }] })] }
  }
}

export function createMeterRun(selection: Selection, index: number): Item {
  const scenario = scenarios[index - 1]
  const rerun = scenario === 'empty' || scenario === 'retry'
  const site = rerun ? 'Delta' : 'Ridge ' + index
  const value = rerun ? 38 : index + 10
  const outcome = scenario === 'failed' ? 'Error' : scenario === 'missing' ? 'Missing' : 'Response'
  const trace: Trace = {
    id: 'run-' + String(index).padStart(3, '0'),
    inputId: 'meter-' + site,
    question: 'What was the daily output at ' + site + '?',
    calls: [],
    answer: outcome === 'Response' ? site + ' produced ' + value + ' MWh.' : null,
    duration: '2.7 s',
    tokens: 1510,
    cost: null,
    signals: [],
    ...meterEvidence(index, site, value, selection.example === 'logs'),
  }
  return {
    ...createItem(selection, trace, outcome, buildSpanTree(trace.calls)),
    modes: rerun ? ['Unsupported answer', 'Tool error'] : [],
    error: outcome === 'Error' ? error : undefined,
  }
}
