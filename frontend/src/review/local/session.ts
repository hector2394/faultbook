import type { LocalApi } from '@/local/api'
import type { components, operations } from '@/local/openapi'
type Types = components['schemas']
export type State = Types['ReviewState']
export type Mode = Types['Mode']
export type Label = Types['Label']
export type Rubric = Types['Rubric']
type Command =
  operations['update_review_api_review_post']['requestBody']['content']['application/json']
type Change<T> = T extends { version: number } ? Omit<T, 'version'> : never
export type Save = (change: Change<Command>) => Promise<boolean>

export function modes(state: State) {
  return [...new Map(state.modes.map((m) => [m.id, m])).values()]
}

export function current(state: State, mode?: Mode) {
  const revisions = new Map(state.items.map((i) => [i.id, i.revision]))
  const labels = new Map<string, Label>()
  for (const label of state.history) {
    if (
      !label.reversed &&
      label.mode === (mode?.id ?? 0) &&
      label.rubric === (mode?.revision ?? 0) &&
      label.revision === revisions.get(label.execution)
    )
      labels.set(label.execution, label)
  }
  return labels
}

export function status(label?: Label) {
  if (!label || label.value === 'Unreviewed') return 'Untouched'
  return label.value === 'Defer' ? 'Deferred' : 'Done'
}

export async function exportNotes(api: LocalApi, selected: number[], state: State) {
  const fresh = await api.updateReview({ kind: 'open' })
  if (fresh.version !== state.version) throw new Error('Review changed. Reload before exporting.')
  const selectedIds = new Set(selected)
  const notes = [...current(fresh).values()].filter(
    (entry) => entry.value === 'Fail' && selectedIds.has(entry.id),
  )
  if (notes.length !== selected.length)
    throw new Error('Some notes are no longer available. Reload before exporting.')
  const histories = new Map<string, Label[]>()
  if (notes.length > 1) {
    for (const note of notes) histories.set(note.execution, [])
    for (const label of fresh.history) histories.get(label.execution)?.push(label)
  }
  const records = []
  for (const entry of notes) {
    const history =
      histories.get(entry.execution) ??
      fresh.history.filter((label) => label.execution === entry.execution)
    const trace = await api.getItem(entry.execution)
    const groups = fresh.groups[entry.id] ?? []
    const rubrics = fresh.modes.filter(
      (mode) => groups.includes(mode.id) || history.some((label) => label.mode === mode.id),
    )
    records.push(
      JSON.stringify({
        selection: 'hand-picked',
        trace: { ...trace, review: undefined },
        revision: entry.revision,
        history,
        groups,
        rubrics,
      }) + '\n',
    )
  }
  const latest = await api.updateReview({ kind: 'open' })
  const eligible = new Set([...current(latest).values()].map((label) => label.id))
  if (latest.version !== fresh.version || selected.some((id) => !eligible.has(id)))
    throw new Error('Evidence changed. Reload before exporting.')
  const url = URL.createObjectURL(new Blob(records, { type: 'application/x-ndjson' }))
  const link = document.createElement('a')
  link.download = 'review-examples.jsonl'
  link.href = url
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
