import type { Example, ModeId, Report, Sample } from '@/model'

type Page = 'overview' | 'judges' | 'review'

export function href(page: Page, mode: ModeId, id?: string) {
  return `#/${page}/${mode}${id ? '/' + encodeURIComponent(id) : ''}`
}

export function findReport(sample: Sample, mode?: string): Report {
  const report = sample.reports.find((item) => item.id === mode) ?? sample.reports[0]
  if (!report) throw new Error('The sample needs a judge report.')
  return report
}

export function getRoute(sample: Sample, hash: string) {
  const [, page, mode, traceId] = hash.split('/')
  const report = findReport(sample, mode)
  const example = sample.development.find((item) => item.trace.id === report.exampleId)
  if (!example) throw new Error('Missing development example.')
  if (page === 'overview') return { page, report } as const
  if (page !== 'review') return { page: 'judges', report, example } as const
  const practice = sample.practice.some((item) => encodeURIComponent(item.trace.id) === traceId)
  const queue = practice ? sample.practice : sample.development
  const item = queue.find((item) => encodeURIComponent(item.trace.id) === traceId) ?? example
  const active = findReport(sample, modeFor(item, report))
  return { page, report: active, item, queue, practice } as const
}

function modeFor(item: Example, selected: Report) {
  return item.trace.id === selected.exampleId ? selected.id : item.mode
}

export function reviewLink(item: Example, selected: Report) {
  return href('review', modeFor(item, selected), item.trace.id)
}

export type ReviewRoute = Extract<ReturnType<typeof getRoute>, { page: 'review' }>
