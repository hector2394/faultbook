import type { Trace } from '@/model'

export type Span = {
  id: string
  parentId?: string
  name: string
  detail: string
  callId?: string
}

export type Revision = {
  batch: string
  version: number
  values: Record<string, string>
}

export type Item = {
  trace: Trace
  spans: Span[]
  batches: string[]
  source: string
  role: string
  outcome: 'Response' | 'Error' | 'Missing'
  modes: string[]
  reference?: string
  error?: string
  metadata?: string
  projection?: { batch: string; version: number; producerId?: string }
  revisions?: Revision[]
  conflict?: { batch: string; answer: string }
}

export function hasConflict(item: Item) {
  return !!item.conflict || !!item.revisions?.length
}

export const fields = {
  input: 'Input',
  response: 'Actual response',
  reference: 'Reference',
  inputId: 'Input ID',
  executionId: 'Execution ID',
  evidence: 'Ordered evidence',
  metadata: 'Metadata',
  error: 'Execution error',
  missing: 'Missing outcome',
}

export type Field = keyof typeof fields
export type Mapping = Record<Field, string>
export type PreviewField = {
  pointer: string
  value: string
  choices: Field[]
  added?: boolean
  responseWarning?: string
}
export type Selection = {
  example: string
  source: string
  role: 'development' | 'challenge' | 'test' | 'audit'
}
export type Preview =
  | { kind: 'aggregate'; count: number }
  | { kind: 'direct'; count: number }
  | {
      kind: 'map'
      count: number
      fields: PreviewField[]
      mapping: Mapping
      version?: number
      required: Field[]
    }

export type Workspace = {
  items: Item[]
  replays?: Map<string, string>
  mappings: Map<string, { version: number; mapping: Mapping }>
}
export type Summary = { new: number; unchanged: number; enriched: number; conflicting: number }
export type Match = { id: string; question: string; candidates: string[] }
export type ImportRequest = {
  mapping?: Mapping
  confirmed?: boolean
  reviewed?: boolean
  corrected?: boolean
  decisions?: Record<string, string>
}
export type Validation =
  | { kind: 'matches'; matches: Match[] }
  | { kind: 'failed'; message: string; correction?: boolean }
  | { kind: 'aggregate'; summary: Summary }
  | { kind: 'ready'; summary: Summary; workspace: Workspace }

export type IngestAdapter = {
  examples: { id: string; name: string; reader: string; description: string }[]
  sources: string[]
  preview: (selection: Selection, workspace: Workspace) => Preview
  validate: (
    selection: Selection,
    workspace: Workspace,
    request: ImportRequest,
    signal: AbortSignal,
  ) => Promise<Validation>
}
