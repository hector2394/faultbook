import type { Item } from '@/ingest/display'
import { inputReviews, inputSummary } from '@/ingest/inputReview'

export type InputGroup = { runs: number; sources: Set<string>; ids: Set<string> }

export function groupInputs(items: Item[]) {
  const reviews = inputReviews(items)
  const groups = new Map<string, InputGroup>()
  for (const item of items) {
    const { group, inputId } = inputSummary(item)
    if (!group || reviews.has(item.trace.id)) continue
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
  return {
    reviews,
    forItem(item: Item) {
      const { group } = inputSummary(item)
      if (group && !reviews.has(item.trace.id)) return groups.get(group)
    },
  }
}

export type InputGroups = ReturnType<typeof groupInputs>
