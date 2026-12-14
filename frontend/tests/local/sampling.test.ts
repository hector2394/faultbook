import { expect, it } from 'vitest'
import { samplingSelection } from '@/local/sampling'

it('records hand-picked challenge cases separately without inventing a fourth split', () => {
  expect(samplingSelection('challenge')).toEqual({
    split: 'development',
    selection: { method: 'challenge' },
  })
})

it.each(['development', 'test', 'audit'] as const)(
  'leaves the sampling method unknown for %s',
  (split) => {
    expect(samplingSelection(split)).toEqual({ split, selection: { method: 'unknown' } })
  },
)
