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
  conflicting: boolean
  values: Record<string, string>
  evidence: Evidence
}

export type Evidence = {
  trace: Trace
  inputGroupId: string
  provisionalInput?: boolean
  batch?: string
  spans: Span[]
  outcome: 'Response' | 'Error' | 'Missing'
  reference?: string
  error?: string
  metadata?: string
  projection?: { batch: string; version: number; producerId?: string; matchKey: string }
}

export type Item = Evidence & {
  source: string
  batches: string[]
  roles: Record<string, string[]>
  modes: string[]
  revisions?: Revision[]
  batchHistory?: { conflicting: boolean; versions: BatchEvidence[] }
  resolution?: Resolution
}

export type BatchEvidence = Evidence & { batch: string }
export type EvidenceChoice = { kind: 'batch'; batch: string } | { kind: 'mapping'; version: number }
export type Resolution = { choice: EvidenceChoice; reason: string; needsReview?: boolean }

export function evidenceVersions(item: Item): Evidence[] {
  if (item.batchHistory) return item.batchHistory.versions
  return item.revisions ? [...item.revisions.map((revision) => revision.evidence), item] : [item]
}

export function hasConflict(item: Item) {
  return !!item.batchHistory?.conflicting || !!item.revisions?.some((entry) => entry.conflicting)
}

export function selectedVersion(item: Item) {
  const { resolution } = item
  if (!resolution || resolution.needsReview) return
  const { choice } = resolution
  return evidenceVersions(item).find((version) =>
    choice.kind === 'batch'
      ? version.batch === choice.batch
      : version.projection?.version === choice.version,
  )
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
export const mappingFields = Object.keys(fields) as Field[]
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
  imports?: Map<string, { executionIds: string[]; mappingKeys: Set<string> }>
  aggregateRoles?: Map<string, Set<Selection['role']>>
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
export type MappingPreview = Extract<Preview, { kind: 'map' }>

export function needsConfirmation(plan: MappingPreview, request: ImportRequest) {
  return !request.confirmed || (plan.fields.some((field) => field.added) && !request.reviewed)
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
  confirm: (
    selection: Selection,
    workspace: Workspace,
    result: Extract<Validation, { kind: 'ready' | 'aggregate' }>,
  ) => Workspace
  validate: (
    selection: Selection,
    workspace: Workspace,
    request: ImportRequest,
    signal: AbortSignal,
  ) => Promise<Validation>
}
