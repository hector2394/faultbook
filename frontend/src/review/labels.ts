import type { Example } from '@/model'

export type Decision = { outcome: 'Pass' | 'Defer' } | { outcome: 'Fail'; note: string }
type Revision = { id: string; decision: Decision; informed: boolean }
export type Practice = {
  history: (Revision | { undo: number })[]
  current: Record<string, Revision | undefined>
  revealed: string[]
}

export const emptyPractice: Practice = { history: [], current: {}, revealed: [] }

export function remaining(queue: Example[], inputId: string, state: Practice) {
  return queue.filter((item) => {
    const verdict = state.current[item.trace.id]?.decision.outcome
    return item.trace.inputId === inputId && (!verdict || verdict === 'Defer')
  }).length
}

export function save(state: Practice, item: Example, decision: Decision): Practice {
  if (decision.outcome === 'Fail' && !decision.note.trim()) {
    throw new Error('Explain the failure before saving.')
  }
  const { id, inputId } = item.trace
  const revision = { id, decision, informed: state.revealed.includes(inputId) }
  return {
    ...state,
    history: [...state.history, revision],
    current: { ...state.current, [id]: revision },
  }
}

export function reveal(state: Practice, queue: Example[], inputId: string): Practice {
  if (remaining(queue, inputId, state)) throw new Error('Complete the input group first.')
  return { ...state, revealed: [...state.revealed, inputId] }
}

export function undo(state: Practice): { id: string; state: Practice } | undefined {
  const reversed = new Set(state.history.flatMap((entry) => ('undo' in entry ? [entry.undo] : [])))
  const active = state.history.flatMap((entry, index) =>
    'id' in entry && !reversed.has(index) ? [{ entry, index }] : [],
  )
  const last = active.pop()
  if (!last) return
  const { id } = last.entry
  const previous = active.reverse().find(({ entry }) => entry.id === id)?.entry
  return {
    id,
    state: {
      ...state,
      history: [...state.history, { undo: last.index }],
      current: { ...state.current, [id]: previous },
    },
  }
}
