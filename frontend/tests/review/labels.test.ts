import { describe, expect, it } from 'vitest'
import { practice } from '@/fixtures/examples'
import { emptyPractice, remaining, reveal, save, undo } from '@/review/labels'

const [first, retry] = practice
if (!first || !retry) throw new Error('Expected the practice pair')
const { inputId } = first.trace

describe('local decisions', () => {
  it('rejects whitespace as a failure reason', () => {
    expect(() => save(emptyPractice, first, { outcome: 'Fail', note: ' \n ' })).toThrow(/Explain/)
  })

  it('keeps verdicts hidden across reruns and deferrals', () => {
    const one = save(emptyPractice, first, { outcome: 'Fail', note: 'No rows' })
    expect(one.current[retry.trace.id]).toBeUndefined()
    const deferred = save(one, retry, { outcome: 'Defer' })
    expect(remaining(practice, inputId, deferred)).toBe(1)
    expect(() => reveal(deferred, practice, inputId)).toThrow(/Complete/)
    const done = save(deferred, retry, { outcome: 'Pass' })
    expect(remaining(practice, inputId, done)).toBe(0)
    const shown = reveal(done, practice, inputId)
    const changed = save(shown, first, { outcome: 'Pass' })
    expect(changed.current[first.trace.id]?.informed).toBe(true)
    const previous = undo(changed)?.state
    expect(previous?.current[first.trace.id]).toMatchObject({
      decision: { note: 'No rows' },
      informed: false,
    })
    expect(previous?.revealed).toContain(inputId)
  })

  it('undo keeps the history without reviving previously reversed decisions', () => {
    const pass = save(emptyPractice, first, { outcome: 'Pass' })
    const reversed = undo(pass)
    if (!reversed) throw new Error('Expected an undo')
    const deferred = save(reversed.state, first, { outcome: 'Defer' })
    const previous = undo(deferred)?.state
    expect(previous?.history).toHaveLength(4)
    expect(previous?.current[first.trace.id]).toBeUndefined()
  })
})
