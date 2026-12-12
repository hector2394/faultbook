import { useMemo, useState } from 'react'
import {
  evidenceVersions,
  hasConflict,
  selectedVersion,
  type Item,
  type Resolution,
  type Workspace,
} from '@/ingest/display'
import { inputConflictSignal } from '@/ingest/inputReview'
import { groupInputs, type InputGroups } from './inputs'

const emptyFilters = { search: '', batch: '', outcome: '', mode: '', signal: '' }

export function itemSignals(item: Item, groups: InputGroups) {
  const input = groups.forItem(item)
  const review = groups.reviews.has(item.trace.id)
  const shared = input && (input.sources.size > 1 || input.ids.size > 1)
  const conflict = hasConflict(item)
  if (!shared && !conflict && !review) return item.trace.signals ?? []
  const signals = evidenceVersions(item).flatMap(({ trace }) => trace.signals ?? [])
  if (shared) signals.push('Shared input')
  if (conflict) signals.unshift(selectedVersion(item) ? 'Resolved conflict' : 'Conflict')
  if (review) signals.unshift(inputConflictSignal)
  return [...new Set(signals)]
}

export function useItems() {
  const [workspace, setWorkspace] = useState<Workspace>(() => ({ items: [], mappings: new Map() }))
  const [filters, setFilters] = useState(emptyFilters)
  const [selected, select] = useState<string>()
  const { items } = workspace
  const groups = useMemo(() => groupInputs(items), [items])
  const filtered = useMemo(() => {
    const { search, batch, outcome, mode, signal } = filters
    const term = search.trim().toLowerCase()
    return items.filter((item) => {
      const { batches, outcome: state, modes } = item
      return (
        (!batch || batches.includes(batch)) &&
        (!outcome || state === outcome) &&
        (!mode || modes.includes(mode)) &&
        (!signal ||
          (signal === 'Conflict'
            ? hasConflict(item)
            : itemSignals(item, groups).includes(signal))) &&
        (!term ||
          evidenceVersions(item).some(({ trace }) =>
            [trace.question, trace.inputId, trace.id].some((value) =>
              value.toLowerCase().includes(term),
            ),
          ))
      )
    })
  }, [items, filters, groups])

  function resolve(id: string, resolution: Resolution) {
    setWorkspace((current) => ({
      ...current,
      items: current.items.map((item) => (item.trace.id === id ? { ...item, resolution } : item)),
    }))
  }

  function filter(change: Partial<typeof filters>) {
    setFilters({ ...filters, ...change })
    select(undefined)
  }
  function clear() {
    filter(emptyFilters)
  }
  function apply(next: Workspace) {
    setWorkspace(next)
    if (next.items !== items) clear()
  }
  return { workspace, filtered, filters, filter, clear, selected, select, apply, resolve, groups }
}

export type ItemsState = ReturnType<typeof useItems>
