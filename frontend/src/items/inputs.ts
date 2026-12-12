import { evidenceVersions, type Item } from '@/ingest/display'

export function selectedVersion(item: Item) {
  const { resolution } = item
  if (!item.revisions || !resolution || resolution.needsReview) return
  return evidenceVersions(item).find(
    ({ projection }) => String(projection?.version) === resolution.choice,
  )
}

export function inputSummary(item: Item) {
  const chosen = selectedVersion(item)
  if (chosen)
    return {
      question: chosen.trace.question,
      group: chosen.inputGroupId,
      inputId: chosen.trace.inputId,
    }
  const { trace, revisions } = item
  const changed = revisions?.some(({ evidence }) => evidence.inputGroupId !== item.inputGroupId)
  const disputed =
    changed || revisions?.some(({ evidence }) => evidence.trace.inputId !== trace.inputId)
  return {
    question: changed ? 'Conflicting inputs' : trace.question,
    group: disputed ? undefined : item.inputGroupId,
    inputId: trace.inputId,
  }
}

export type InputGroup = { runs: number; sources: Set<string>; ids: Set<string> }

export function groupInputs(items: Item[]) {
  const groups = new Map<string, InputGroup>()
  for (const item of items) {
    const { group, inputId } = inputSummary(item)
    if (!group) continue
    const input = groups.get(group) ?? {
      runs: 0,
      sources: new Set<string>(),
      ids: new Set<string>(),
    }
    input.runs++
    input.sources.add(item.source)
    input.ids.add(inputId)
    groups.set(group, input)
  }
  return groups
}
