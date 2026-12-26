import type { MappingRequest, Json, Mapping } from './api'

export const evidenceFields = [
  ['input', 'Input'],
  ['response', 'Actual response'],
  ['reference', 'Reference'],
  ['input_id', 'Input ID'],
  ['execution_id', 'Execution ID'],
  ['evidence', 'Ordered evidence'],
  ['error', 'Execution error'],
  ['missing', 'Missing outcome'],
] as const

export const gradeFields = [
  ['external_verdict', 'External verdict'],
  ['external_error', 'Grader error'],
  ['external_version', 'Grader version'],
] as const

export const mappingFields = [...evidenceFields, ...gradeFields] as const

export type MappingField = (typeof mappingFields)[number][0]

function isObject(value: Json): value is { [key: string]: Json } {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

function parseTemplate(text: string): { [key: string]: Json } | undefined {
  try {
    const value: Json = JSON.parse(text)
    if (isObject(value)) return value
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error
  }
}

function escapeSegment(segment: string): string {
  return segment.replaceAll('~', '~0').replaceAll('/', '~1')
}

function* pointers(value: Json, path = '', depth = 0): Generator<string> {
  if (depth > 64 || path.length > 4096) return
  if (path) yield path
  if (value !== null && typeof value === 'object') {
    for (const [segment, child] of Object.entries(value)) {
      yield* pointers(child, path + '/' + escapeSegment(segment), depth + 1)
    }
  }
}

export function previewPointers(text: string): string[] {
  const template = parseTemplate(text)
  if (!template) return []
  const fields: string[] = []
  for (const path of pointers(template)) {
    if (fields.length === 256) break
    fields.push(path)
  }
  return fields
}

export function readMapping(form: FormData): MappingRequest | undefined {
  const template = parseTemplate(String(form.get('template') ?? ''))
  const input = String(form.get('input') ?? '')
  const response = String(form.get('response') ?? '')
  if (!template || !input || !response || form.get('confirmed') !== 'on') return
  const mapping: Mapping = { input, response, response_confirmed: true }
  for (const [key] of mappingFields) {
    if (key === 'input' || key === 'response') continue
    const path = String(form.get(key) ?? '')
    if (path) mapping[key] = path
  }
  const metadata = form.getAll('metadata').map(String)
  if (metadata.length) mapping.metadata = metadata
  return { template, mapping }
}
