import { useMemo, useState } from 'react'
import { hasConflict, type Workspace } from '@/ingest/display'

const emptyFilters = { search: '', batch: '', outcome: '', mode: '', signal: '' }

export function useItems() {
  const [workspace, setWorkspace] = useState<Workspace>(() => ({ items: [], mappings: new Map() }))
  const [filters, setFilters] = useState(emptyFilters)
  const [selected, select] = useState<string>()
  const { items } = workspace
  const filtered = useMemo(() => {
    const { search, batch, outcome, mode, signal } = filters
    const term = search.trim().toLowerCase()
    return items.filter((item) => {
      const { trace, batches, outcome: state, modes } = item
      return (
        (!batch || batches.includes(batch)) &&
        (!outcome || state === outcome) &&
        (!mode || modes.includes(mode)) &&
        (!signal ||
          (signal === 'Conflict' ? hasConflict(item) : trace.signals?.includes(signal))) &&
        [trace.question, trace.inputId, trace.id].some((value) =>
          value.toLowerCase().includes(term),
        )
      )
    })
  }, [items, filters])

  function filter(change: Partial<typeof filters>) {
    setFilters({ ...filters, ...change })
    select(undefined)
  }
  function clear() {
    filter(emptyFilters)
  }
  function apply(next: Workspace) {
    setWorkspace(next)
    clear()
  }
  return { workspace, filtered, filters, filter, clear, selected, select, apply }
}

export type ItemsState = ReturnType<typeof useItems>
