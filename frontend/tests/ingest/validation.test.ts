import { expect, it } from 'vitest'
import { checkImport } from '@/ingest/useImport'
import { fixture } from '@/ingest/fixture'

it('separates safe validation failures from unexpected adapter errors and cancellation', async () => {
  const request = { example: 'spans', source: 'grid', role: 'development' } as const
  const workspace = { items: [], mappings: new Map() }
  const controller = new AbortController()
  const run = (validate: typeof fixture.validate) =>
    checkImport({ ...fixture, validate }, request, workspace, {}, controller.signal)
  const expected = { kind: 'failed', message: 'One missing field', correction: true } as const
  expect(await run(async () => expected)).toEqual(expected)
  const unexpected = await run(async () => {
    throw new Error('hidden details')
  })
  expect(unexpected).toEqual({ kind: 'unavailable' })
  expect(
    await run(async () => {
      controller.abort()
      throw controller.signal.reason
    }),
  ).toBeUndefined()
})
