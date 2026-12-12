import { evidenceVersions, hasConflict, type Item } from '@/ingest/display'
import { importPath, itemsPath } from '@/paths'
import type { Example, ModeId, Report, Sample } from '@/model'

export { importPath, itemsPath }

type Page = 'overview' | 'judges' | 'review'

export function href(page: Page, mode: ModeId, id?: string) {
  return `#/${page}/${mode}${id ? '/' + encodeURIComponent(id) : ''}`
}

function stepPath(step?: string) {
  return step ? '/steps/' + encodeURIComponent(step) : ''
}

export function itemLink(id: string, step?: string, version?: number) {
  const path = itemsPath + '/' + encodeURIComponent(id)
  const mapping = version === undefined ? '' : '/versions/' + version
  return path + mapping + stepPath(step)
}

export function batchLink(id: string, batch: string, step?: string) {
  const path = itemLink(id) + '/batches/' + encodeURIComponent(batch)
  return path + stepPath(step)
}

export function evidenceLink(item: Item, step: string) {
  if (item.batch) return batchLink(item.trace.id, item.batch, step)
  return itemLink(item.trace.id, step, item.revisions ? item.projection?.version : undefined)
}

export function findReport(sample: Sample, mode?: string) {
  return mode === undefined ? sample.reports[0] : sample.reports.find((item) => item.id === mode)
}

const unavailable = { page: 'unavailable' } as const

function itemRoute(items: Item[], hash: string) {
  if (hash === itemsPath) return { page: 'items' } as const
  const [, , id, section, token, , stepId] = hash.split('/')
  const item = items.find(({ trace }) => encodeURIComponent(trace.id) === id)
  if (!item) return unavailable
  if (hash === itemLink(item.trace.id)) {
    const evidence = item.revisions && hasConflict(item) ? undefined : item
    return { page: 'trace', item, evidence, step: undefined } as const
  }
  const versioned = section === 'versions' || section === 'batches'
  const versions = evidenceVersions(item)
  // An unversioned step belongs to the original evidence, even if a later version adds the step.
  const original = item.batchHistory?.conflicting ? item : versions[0]!
  const candidates = versioned ? versions : [original]
  for (const evidence of candidates) {
    const version = section === 'versions' ? evidence.projection?.version : undefined
    if (section === 'versions' && (!item.revisions || String(version) !== token)) continue
    const step = evidence.spans.find(
      (span) => encodeURIComponent(span.id) === (versioned ? stepId : token),
    )
    const target =
      section === 'batches' && evidence.batch
        ? batchLink(item.trace.id, evidence.batch, step?.id)
        : itemLink(item.trace.id, step?.id, version)
    if (hash === target) return { page: 'trace', item, evidence, step } as const
  }
  return unavailable
}

export function getRoute(sample: Sample, hash: string, items: Item[] = []) {
  if (hash === importPath) return { page: 'import' } as const
  if (hash.startsWith(itemsPath)) return itemRoute(items, hash)
  const entrance = hash === '' || hash === '#/'
  const [, page, mode, traceId] = hash.split('/')
  const report = findReport(sample, entrance ? undefined : mode)
  if (!report) return entrance ? ({ page: 'items' } as const) : unavailable
  if (hash === href('overview', report.id)) return { page: 'overview', report } as const
  if (entrance || hash === href('judges', report.id)) {
    const example = sample.development.find((item) => item.trace.id === report.exampleId)
    return example ? ({ page: 'judges', report, example } as const) : unavailable
  }
  if (page !== 'review') return unavailable
  const practice = sample.practice.some((item) => encodeURIComponent(item.trace.id) === traceId)
  const queue = practice ? sample.practice : sample.development
  const item = queue.find((item) => encodeURIComponent(item.trace.id) === traceId)
  if (!item || reviewLink(item, report) !== hash) return unavailable
  return { page, report, item, queue, practice } as const
}

function modeFor(item: Example, selected: Report) {
  return item.trace.id === selected.exampleId ? selected.id : item.mode
}

export function reviewLink(item: Example, selected: Report) {
  return href('review', modeFor(item, selected), item.trace.id)
}

export type ReviewRoute = Extract<ReturnType<typeof getRoute>, { page: 'review' }>
