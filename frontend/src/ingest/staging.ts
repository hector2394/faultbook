import { compareItems, possibleMatches } from './comparison'
import {
  mappingFields,
  type ImportRequest,
  type Item,
  type Mapping,
  type Match,
  type Selection,
  type Summary,
  type Validation,
  type Workspace,
} from './display'
import { fileKey } from './receipts'
import { projectRow } from './rows'
import { createMeterRun, logRuns } from './traces'

export const emptySummary = (): Summary => ({ new: 0, unchanged: 0, enriched: 0, conflicting: 0 })

function recordRole(item: Item, { example, role }: Selection): Item {
  const prior = item.roles[example] ?? []
  if (prior.includes(role)) return item
  return {
    ...item,
    batches: prior.length ? item.batches : [...item.batches, example],
    roles: { ...item.roles, [example]: [...prior, role] },
  }
}

function mappingKey(mapping?: Mapping) {
  return JSON.stringify(mapping ? mappingFields.map((field) => mapping[field]) : null)
}

function replay(workspace: Workspace, selection: Selection, ids: string[]): Validation {
  const known = new Set(ids)
  const items = workspace.items.map((item) =>
    known.has(item.trace.id) ? recordRole(item, selection) : item,
  )
  return {
    kind: 'ready',
    summary: { ...emptySummary(), unchanged: ids.length },
    workspace: { ...workspace, items },
  }
}

function saveMapping(workspace: Workspace, source: string, mapping: Mapping) {
  const saved = workspace.mappings.get(source)
  if (saved && mappingKey(saved.mapping) === mappingKey(mapping)) return saved.version
  const version = (saved?.version ?? 0) + 1
  workspace.mappings.set(source, { version, mapping: { ...mapping } })
  return version
}

function projectFile(selection: Selection, count: number, draft: Workspace, mapping?: Mapping) {
  if (!mapping)
    return Array.from({ length: count }, (_, index) =>
      createMeterRun(selection, selection.example === 'logs' ? logRuns[index]! : index + 1),
    )
  const version = saveMapping(draft, selection.source, mapping)
  return Array.from({ length: count }, (_, index) =>
    projectRow(selection, mapping, index + 1, version),
  )
}

function reviewMatches(
  matches: Match[],
  decisions: ImportRequest['decisions'],
  rows: Item[],
  known: Map<string, Item>,
  aliases: Map<string, string>,
) {
  for (const { id, candidates } of matches) {
    const decision = decisions?.[id]
    if (!decision || (decision !== 'separate' && !candidates.includes(decision))) return false
    if (known.has(id) || aliases.has(id)) {
      // A shared producer ID cannot carry a decision for every file.
      const index = rows.findIndex((row) => row.trace.id === id)
      const row = rows[index]!
      const localId = `${row.source}/${row.projection!.batch}-row-${index + 1}`
      row.trace.id = decision === 'separate' ? localId : decision
    } else if (decision !== 'separate') aliases.set(id, decision)
  }
  return true
}

function collectExecutionIds(
  rows: Item[],
  aliases: Map<string, string>,
  known: Map<string, Item>,
  originalIds?: string[],
) {
  return rows.map(({ trace, projection }, index) => {
    // The same file keeps its reviewed execution even after an ID edit.
    const id = originalIds?.[index] ?? aliases.get(trace.id) ?? trace.id
    if (id !== trace.id && projection?.producerId && !known.has(trace.id) && !aliases.has(trace.id))
      aliases.set(trace.id, id)
    return id
  })
}

function mergeRows(
  selection: Selection,
  rows: Item[],
  items: Map<string, Item>,
  executionIds: string[],
) {
  const summary = emptySummary()
  for (const [index, row] of rows.entries()) {
    const id = executionIds[index]!
    const previous = items.get(id)
    if (!previous) {
      summary.new++
      items.set(id, row)
    } else {
      const { item, outcome } = compareItems(recordRole(previous, selection), row)
      summary[outcome]++
      items.set(id, item)
    }
  }
  return summary
}

function createDraft(workspace: Workspace) {
  return {
    ...workspace,
    mappings: new Map(workspace.mappings),
    replays: new Map(workspace.replays),
    imports: new Map(workspace.imports),
  }
}

export function stage(
  selection: Selection,
  workspace: Workspace,
  count: number,
  request: ImportRequest,
): Validation {
  const file = fileKey(selection)
  const receipt = workspace.imports?.get(file)
  const mappingId = mappingKey(request.mapping)
  if (receipt?.mappingKeys.has(mappingId)) return replay(workspace, selection, receipt.executionIds)

  const items = new Map(workspace.items.map((row) => [row.trace.id, row]))
  const draft = createDraft(workspace)
  const rows = projectFile(selection, count, draft, request.mapping)
  if (request.mapping && !receipt) {
    const matches = possibleMatches(rows, workspace, items)
    if (!reviewMatches(matches, request.decisions, rows, items, draft.replays))
      return { kind: 'matches', matches }
  }
  const executionIds = collectExecutionIds(rows, draft.replays, items, receipt?.executionIds)
  const summary = mergeRows(selection, rows, items, executionIds)
  draft.imports.set(file, {
    executionIds,
    mappingKeys: new Set(receipt?.mappingKeys).add(mappingId),
  })
  draft.items = [...items.values()]
  return { kind: 'ready', summary, workspace: draft }
}
