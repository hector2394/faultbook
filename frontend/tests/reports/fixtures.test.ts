import { describe, expect, it } from 'vitest'
import { sample } from '@/fixtures/sample'
import { getRoute, href } from '@/layout/navigation'

describe('illustrations', () => {
  it('only the retry with a row supports the identical answer', () => {
    const [empty, recovered] = sample.development
    if (!empty || !recovered) throw new Error('Missing retry examples')
    expect(empty.trace.id).not.toBe(recovered.trace.id)
    expect(empty.trace.inputId).toBe(recovered.trace.inputId)
    expect(empty.trace.answer).toBe(recovered.trace.answer)
    expect(empty.trace.calls[0]?.result.kind).toBe('error')
    expect(recovered.trace.calls[0]).toEqual(empty.trace.calls[0])
    expect(empty.trace.calls[1]?.result).toEqual({ kind: 'rows', rows: [] })
    const response = recovered.trace.calls[1]?.result
    if (response?.kind !== 'rows' || !response.rows[0]) throw new Error('Expected evidence')
    const { value, unit } = response.rows[0]
    expect(recovered.trace.answer).toContain(`${value} ${unit}`)
    expect(empty.review?.verdict).not.toBe(empty.prediction.verdict)
    expect(recovered.review?.verdict).toBe('Pass')
  })

  it('keeps practice inputs separate and does not include locked traces in navigation', () => {
    const inputs = new Set(sample.development.map((item) => item.trace.inputId))
    for (const { trace, review } of sample.practice) {
      expect(inputs.has(trace.inputId)).toBe(false)
      expect(review).toBeUndefined()
    }
    const route = getRoute(sample, '#/review/evidence/not-in-sample')
    expect(route).toEqual({ page: 'unavailable' })
    const allowed = getRoute(sample, '#/review/evidence/dev-042')
    if (allowed.page !== 'review') throw new Error('Expected the development queue')
    expect(allowed.item.review).toBeDefined()
    expect(allowed.queue).toBe(sample.development)
  })
})

describe.each(sample.reports)('$name report', (report) => {
  it('reconciles all denominators, rates, bounds and preset decisions', () => {
    const { requested, valid, failed, missing, deferred, rates } = report.validation
    expect(valid + missing + failed + deferred).toBe(requested)
    expect(rates.reduce((sum, item) => sum + item.total, 0)).toBe(valid)
    for (const item of rates) {
      expect(item.rate).toBeCloseTo((item.count * 100) / item.total, 1)
      if (valid !== requested || deferred !== 0) {
        expect(item.conclusion).toBe('Inconclusive')
        expect(item.lower).toBeUndefined()
        expect(item.upper).toBeUndefined()
        continue
      }
      if (item.lower === undefined) throw new Error('Missing complete validation interval')
      expect(item.lower).toBeLessThanOrEqual(item.rate)
      expect(item.upper).toBeGreaterThanOrEqual(item.rate)
      if (item.upper <= item.limit) expect(item.conclusion).toBe('Meets limit')
      else if (item.lower > item.limit) expect(item.conclusion).toBe('Exceeds limit')
      else expect(item.conclusion).toBe('Inconclusive')
    }
    const { flagged, raw, human, fresh } = report.population
    expect(raw).toBe((flagged * 100) / sample.rateSize)
    expect(human.rate).toBe((human.count * 100) / sample.humanSize)
    expect(human.width).toBeCloseTo(human.upper - human.lower, 1)
    expect(fresh.rate).toBe((fresh.count * 100) / sample.freshSize)
  })

  it('opens the intended development execution and preserves its report context', () => {
    const route = getRoute(sample, href('review', report.id, report.exampleId))
    if (route.page !== 'review') throw new Error('Expected the review screen')
    expect(route.practice).toBe(false)
    expect(route.item.trace.id).toBe(report.exampleId)
    expect(route.report.id).toBe(report.id)
    expect(route.item.trace.calls.some((call) => call.id === route.item.review?.callId)).toBe(true)
  })
})
