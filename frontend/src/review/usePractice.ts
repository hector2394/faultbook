import { useState } from 'react'
import type { Example } from '@/model'
import { emptyPractice, remaining, reveal, save, undo, type Decision } from './labels'

export function usePractice(queue: Example[]) {
  const [state, setState] = useState(emptyPractice)
  const [drafts, setDrafts] = useState<Record<string, string | undefined>>({})
  const [message, setMessage] = useState('')
  const reversed = undo(state)
  const labels = Object.values(state.current)
  const deferred = labels.filter((label) => label?.decision.outcome === 'Defer').length
  const completed = labels.filter((label) => label && label.decision.outcome !== 'Defer').length

  function draft(id: string, value: string | undefined) {
    setDrafts((previous) => ({ ...previous, [id]: value }))
  }

  function record(item: Example, decision: Decision) {
    setState((current) => save(current, item, decision))
    draft(item.trace.id, undefined)
    setMessage(
      `${item.trace.id} · ${decision.outcome === 'Defer' ? 'Deferred' : decision.outcome + ' saved'}`,
    )
  }

  function undoLast() {
    if (!reversed) return
    setState(reversed.state)
    setMessage(`Undid the last label on ${reversed.id}.`)
    return reversed.id
  }

  function reset() {
    setState(emptyPractice)
    setDrafts({})
    setMessage('Practice reset.')
  }

  return {
    state,
    message,
    completed,
    deferred,
    drafts,
    draft,
    record,
    undoLast,
    reset,
    canUndo: !!reversed,
    remaining: (id: string) => remaining(queue, id, state),
    reveal: (id: string) => setState((current) => reveal(current, queue, id)),
  }
}

export type PracticeControls = ReturnType<typeof usePractice>
