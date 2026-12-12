export type ModeId = 'evidence' | 'unit' | 'tool'
export type Outcome = 'Pass' | 'Fail'

export type ToolResult =
  | { kind: 'error'; message: string }
  | { kind: 'rows'; rows: Record<string, string | number | null>[]; truncated?: boolean }
  | { kind: 'text'; text: string; truncated?: boolean }
  | { kind: 'missing' }

export type ToolCall = {
  id: string
  name: string
  arguments: Record<string, unknown>
  result: ToolResult
  latencyMs: number
  repeated?: boolean
}

export type Trace = {
  id: string
  inputId: string
  question: string
  calls: ToolCall[]
  answer: string | null
  duration: string
  tokens: number | null
  cost: string | null
  signals?: string[]
}

export type Prediction = { verdict: Outcome; reason: string }
export type Example = {
  trace: Trace
  mode: ModeId
  prediction: Prediction
  review?: { verdict: Outcome; note: string; callId: string }
}

export type Interval = {
  rate: number
  lower: number
  upper: number
}

export type PointOnly = { rate: number; lower?: never; upper?: never }

export type ErrorRate = {
  name: 'Misses' | 'False alarms'
  count: number
  total: number
  limit: number
} & (
  | (Interval & { conclusion: 'Inconclusive' | 'Meets limit' | 'Exceeds limit' })
  | (PointOnly & { conclusion: 'Inconclusive' })
)

export type Report = {
  id: ModeId
  name: string
  judge: string
  rubric: { version: string; rule: string }
  exampleId: string
  check?: Prediction & { callId: string }
  validation: {
    requested: number
    valid: number
    missing: number
    failed: number
    deferred: number
    rates: ErrorRate[]
    exclusions: string
  }
  population: {
    flagged: number
    raw: number
    human: Interval & { count: number; width: number }
    fresh: { count: number; rate: number }
    withheld: string
  }
}

export type Sample = {
  project: string
  population: string
  rateSize: number
  humanSize: number
  freshSize: number
  reports: Report[]
  development: Example[]
  practice: Example[]
}
