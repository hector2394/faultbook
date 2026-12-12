import { evidenceVersions, selectedVersion, type Item } from './display'

export const inputConflictSignal = 'Input ID conflict'

function activeInputs(item: Item) {
  const chosen = selectedVersion(item)
  return chosen ? [chosen] : evidenceVersions(item)
}

export function inputSummary(item: Item) {
  const versions = activeInputs(item)
  const input = versions.at(-1)!
  const changed = versions.some((version) => version.inputGroupId !== input.inputGroupId)
  const disputed =
    changed || versions.some((version) => version.trace.inputId !== input.trace.inputId)
  return {
    question: changed ? 'Conflicting inputs' : input.trace.question,
    group: disputed ? undefined : input.inputGroupId,
    inputId: input.trace.inputId,
  }
}

// Separate executions can still disagree about the content of a producer's input ID.
export function inputReviews(items: Item[]) {
  const byId = new Map<string, { groups: Set<string>; runs: Set<Item> }>()
  for (const item of items) {
    for (const input of activeInputs(item)) {
      if (input.provisionalInput) continue
      const key = JSON.stringify([item.source, input.trace.inputId])
      const entry = byId.get(key) ?? { groups: new Set<string>(), runs: new Set<Item>() }
      entry.groups.add(input.inputGroupId)
      entry.runs.add(item)
      byId.set(key, entry)
    }
  }
  const reviews = new Map<string, Item[]>()
  for (const { groups, runs } of byId.values()) {
    if (groups.size < 2 || runs.size < 2) continue
    const peers = [...runs]
    for (const { trace } of runs) {
      const prior = reviews.get(trace.id)
      reviews.set(trace.id, prior ? [...new Set([...prior, ...peers])] : peers)
    }
  }
  return reviews
}
