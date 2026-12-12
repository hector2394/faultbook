import { evidenceVersions, selectedVersion, type Item } from './display'

export function inputSummary(item: Item) {
  const chosen = selectedVersion(item)
  const input = chosen ?? item
  const versions = !chosen && (item.revisions || item.conflict) ? evidenceVersions(item) : []
  const changed = versions.some((version) => version.inputGroupId !== input.inputGroupId)
  const disputed =
    changed || versions.some((version) => version.trace.inputId !== input.trace.inputId)
  return {
    question: changed ? 'Conflicting inputs' : input.trace.question,
    group: disputed ? undefined : input.inputGroupId,
    inputId: input.trace.inputId,
    provisional: input.provisionalInput,
  }
}

// Separate executions can still disagree about the content of a producer's input ID.
export function inputReviews(items: Item[]) {
  const byId = new Map<string, { first: string; different: boolean; runs: Item[] }>()
  for (const item of items) {
    const { group, inputId, provisional } = inputSummary(item)
    if (!group || provisional) continue
    const key = JSON.stringify([item.source, inputId])
    const entry = byId.get(key)
    if (entry) {
      entry.different ||= entry.first !== group
      entry.runs.push(item)
    } else byId.set(key, { first: group, different: false, runs: [item] })
  }
  const reviews = new Map<string, Item[]>()
  for (const { different, runs } of byId.values()) {
    if (!different) continue
    for (const run of runs) reviews.set(run.trace.id, runs)
  }
  return reviews
}
