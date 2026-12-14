import type { ImportSplit, ImportStart } from './api'

const reservedLabels = { test: 'Reserved test', audit: 'Reserved audit' } as const

export const reservedImportNotice =
  'Reserved imports do not add browsable items. Matching development items may be hidden.'

export function reservedSamplingLabel(split: ImportSplit) {
  return split === 'test' || split === 'audit' ? reservedLabels[split] : undefined
}

export const samplingRoles = [
  ['development', 'Development'],
  ['challenge', 'Challenge cases'],
  ['test', reservedLabels.test],
  ['audit', reservedLabels.audit],
] as const

export type SamplingRole = (typeof samplingRoles)[number][0]

export function samplingSelection(role: SamplingRole): Pick<ImportStart, 'split' | 'selection'> {
  if (role === 'challenge') return { split: 'development', selection: { method: 'challenge' } }
  return { split: role, selection: { method: 'unknown' } }
}
