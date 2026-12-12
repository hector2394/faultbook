import type { Evidence, Item } from '@/ingest/display'
import { inputReviews, inputSummary } from '@/ingest/inputReview'

export type InputGroup = { runs: number; sources: Set<string>; ids: Set<string> }

export function groupInputs(items: Item[]) {
  const reviews = inputReviews(items)
  const groups = new Map<string, InputGroup>()
  const summaries = new Map<string, ReturnType<typeof inputSummary>>()
  for (const item of items) {
    const summary = inputSummary(item)
    summaries.set(item.trace.id, summary)
    const { group, inputId } = summary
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
    questionFor(item: Item) {
      return summaries.get(item.trace.id)!.question
    },
    forItem(item: Item, evidence?: Evidence) {
      const { group, inputId } = summaries.get(item.trace.id)!
      if (!group || reviews.has(item.trace.id)) return
      if (evidence && (group !== evidence.inputGroupId || inputId !== evidence.trace.inputId))
        return
      return groups.get(group)
    },
  }
}

export type InputGroups = ReturnType<typeof groupInputs>
