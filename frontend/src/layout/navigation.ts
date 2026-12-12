import type { Item } from '@/ingest/display'
import type { Example, ModeId, Report, Sample } from '@/model'

export const itemsPath = '#/items'
export const importPath = '#/import'

type Page = 'overview' | 'judges' | 'review'

export function href(page: Page, mode: ModeId, id?: string) {
  return `#/${page}/${mode}${id ? '/' + encodeURIComponent(id) : ''}`
}

export function itemLink(id: string, step?: string) {
  return (
    itemsPath + '/' + encodeURIComponent(id) + (step ? '/steps/' + encodeURIComponent(step) : '')
  )
}

export function findReport(sample: Sample, mode?: string) {
  return mode === undefined ? sample.reports[0] : sample.reports.find((item) => item.id === mode)
}

const unavailable = { page: 'unavailable' } as const

function itemRoute(items: Item[], hash: string) {
  if (hash === itemsPath) return { page: 'items' } as const
  const [, , id, section, stepId] = hash.split('/')
  const item = items.find(({ trace }) => encodeURIComponent(trace.id) === id)
  if (!item) return unavailable
  const step = item.spans.find((span) => encodeURIComponent(span.id) === stepId)
  if (
    hash !== itemLink(item.trace.id) &&
    (section !== 'steps' || !step || hash !== itemLink(item.trace.id, step.id))
  )
    return unavailable
  return { page: 'trace', item, step } as const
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
