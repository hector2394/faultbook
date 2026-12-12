import {
  mappingFields,
  type Field,
  type Mapping,
  type MappingPreview,
  type PreviewField,
  type Selection,
  type Workspace,
} from './display'
import { createItem } from './traces'

const question = 'How much power did North Pier report?'
const response = 'North Pier reported 12 MW.'
const reference = 'The reference is 14 MW.'
const executionId = '90071992547409931234'
const inputId = '90071992547409931233'
const context = 'Use the most recent reading.'
const paths = {
  input: '/messages',
  prompt: '/messages/1/content',
  response: '/result/text',
  reference: '/output',
  inputId: '/input.id',
  nestedId: '/input/id',
  executionId: '/run~1id~0',
  evidence: '/calls',
  metadata: '/meta',
  cached: '/meta/cached',
  error: '/error',
  missing: '/missing',
}
const required: Field[] = ['input', 'response', 'error', 'missing']
const defaults: Mapping = {
  input: paths.input,
  response: '',
  reference: paths.reference,
  inputId: paths.inputId,
  executionId: paths.executionId,
  evidence: paths.evidence,
  metadata: paths.metadata,
  error: paths.error,
  missing: paths.missing,
}
const fields: PreviewField[] = [
  { pointer: paths.input, value: '2 messages', choices: ['input'] },
  { pointer: '/messages/0', value: 'system', choices: [] },
  { pointer: '/messages/0/content', value: context, choices: [] },
  { pointer: '/messages/1', value: 'user', choices: [] },
  { pointer: paths.prompt, value: question, choices: ['input'] },
  { pointer: '/messages/1/channel', value: 'String', choices: [], added: true },
  { pointer: '/result', value: 'Object', choices: [] },
  { pointer: paths.response, value: response, choices: ['response', 'reference'] },
  {
    pointer: paths.reference,
    value: reference,
    choices: ['response', 'reference'],
    responseWarning:
      paths.reference +
      ' holds the reference. Choose ' +
      paths.response +
      ' for the system’s answer.',
  },
  { pointer: paths.inputId, value: inputId, choices: ['inputId'] },
  { pointer: '/input', value: 'Object', choices: [] },
  { pointer: paths.nestedId, value: 'pier', choices: ['inputId'] },
  { pointer: paths.executionId, value: executionId, choices: ['executionId'] },
  { pointer: paths.evidence, value: '1 tool call', choices: ['evidence'] },
  { pointer: paths.metadata, value: 'Object', choices: ['metadata'] },
  { pointer: paths.cached, value: 'false', choices: ['metadata'] },
  { pointer: '/meta/region', value: 'String', choices: [], added: true },
  { pointer: paths.error, value: 'Absent on this row', choices: ['error'] },
  { pointer: paths.missing, value: 'false', choices: ['missing'] },
]

export function previewRows({ example, source }: Selection, workspace: Workspace, count: number) {
  const saved = workspace.mappings.get(source)
  return {
    kind: 'map' as const,
    count,
    fields: fields.filter((field) => !field.added || example === 'changed'),
    required,
    mapping: saved?.mapping ?? defaults,
    version: saved?.version,
  }
}

export function checkPaths(mapping: Mapping, plan: MappingPreview) {
  if (Object.keys(mapping).length !== mappingFields.length)
    return 'Use the fields shown in the picker.'
  if (!mapping.input) return 'Line 1 · Choose the input messages or user prompt.'
  if (mapping.response !== paths.response || mapping.reference === mapping.response)
    return (
      'Line 1 · ' +
      paths.reference +
      ' is the reference. Choose ' +
      paths.response +
      ' for the actual response and keep the reference separate.'
    )
  if (!mapping.error) return 'Line 2 · No response. Map ' + paths.error + ' as the execution error.'
  if (!mapping.missing)
    return 'Line 3 · No response. Map ' + paths.missing + ' as the missing outcome.'
  for (const field of mappingFields) {
    const path = mapping[field]
    if (path === '' && !plan.required.includes(field)) continue
    if (!plan.fields.some((entry) => entry.pointer === path && entry.choices.includes(field)))
      return 'Choose a listed path for ' + field + '.'
  }
}

export function projectRow(selection: Selection, mapping: Mapping, index: number, version: number) {
  const outcome = index === 2 ? 'Error' : index === 3 ? 'Missing' : 'Response'
  const prompt = index === 1 ? question : 'Read meter ' + index + '.'
  const suffix = index === 1 ? '' : '-' + index
  const trace = {
    id: mapping.executionId ? executionId + suffix : selection.example + '-row-' + index,
    inputId:
      (mapping.inputId === paths.inputId ? inputId : mapping.inputId ? 'pier' : 'provisional') +
      suffix,
    question: mapping.input === paths.input ? 'System · ' + context + '\nUser · ' + prompt : prompt,
    answer: outcome === 'Response' ? (index === 1 ? response : 'Reading ' + index + ' MW.') : null,
    calls:
      mapping.evidence && index === 1
        ? [
            {
              id: 'lookup',
              name: 'read_meter',
              arguments: { site: 'North Pier' },
              latencyMs: 86,
              result: { kind: 'rows' as const, rows: [{ value: 12, unit: 'MW' }] },
            },
          ]
        : [],
    duration: 'Latency unknown',
    tokens: null,
    cost: null,
    signals: mapping.inputId ? [] : ['Provisional input'],
  }
  return {
    ...createItem(selection, trace, outcome),
    inputGroupId: JSON.stringify(mapping.input === paths.input ? [context, prompt] : prompt),
    provisionalInput: !mapping.inputId,
    projection: {
      batch: selection.example,
      version,
      producerId: mapping.executionId ? trace.id : undefined,
      matchKey: prompt,
    },
    reference: mapping.reference ? reference : undefined,
    error: outcome === 'Error' ? 'Execution stopped before a response arrived.' : undefined,
    metadata: mapping.metadata
      ? mapping.metadata === paths.metadata
        ? '{"cached":false}'
        : 'false'
      : undefined,
  }
}
