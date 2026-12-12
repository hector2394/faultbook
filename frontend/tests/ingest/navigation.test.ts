import { expect, it } from 'vitest'
import { sample } from '@/fixtures/sample'
import { getRoute } from '@/layout/navigation'

it.each([
  '#/review/evidence/not-in-sample',
  '#/review/evidence',
  '#/review/unit/dev-042',
  '#/review/tool/try-001',
  '#/review/evidence/dev-042/extra',
  '#/judges/unknown',
  '#/judges/unit/dev-058',
  '#/overview',
  '#/items/%zz',
  '#/items/bogus/steps/missing',
  '#/unknown',
])('never substitutes an example or verdict at %s', (hash) => {
  const route = getRoute(sample, hash)
  expect(route.page).toBe('unavailable')
  expect(route).not.toHaveProperty('item')
  expect(route).not.toHaveProperty('example')
  expect(route).not.toHaveProperty('report')
})
