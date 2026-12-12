import { compareItems, possibleMatches } from './comparison'
import {
  mappingFields,
  type ImportRequest,
  type Item,
  type Mapping,
  type Selection,
  type Summary,
  type Validation,
  type Workspace,
} from './display'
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
  return mapping && mappingFields.map((field) => mapping[field])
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

export function stage(
  selection: Selection,
  workspace: Workspace,
  count: number,
  request: ImportRequest,
): Validation {
  const { mapping, decisions } = request
  const { source, example } = selection
  // Each scripted example stands for one immutable file, including the corrected late example.
  const key = JSON.stringify([source, example, mappingKey(mapping)])
  const prior = workspace.imports?.get(key)
  if (prior) return replay(workspace, selection, prior)

  const items = new Map(workspace.items.map((row) => [row.trace.id, row]))
  const mappings = new Map(workspace.mappings)
  const replays = new Map(workspace.replays)
  const saved = mappings.get(source)
  const same =
    saved && mapping && mappingFields.every((field) => saved.mapping[field] === mapping[field])
  const version = same ? saved.version : (saved?.version ?? 0) + 1
  const rows = Array.from({ length: count }, (_, i) => {
    if (mapping) return projectRow(selection, mapping, i + 1, version)
    return createMeterRun(selection, example === 'logs' ? logRuns[i]! : i + 1)
  })
  if (mapping) {
    const matches = possibleMatches(rows, workspace, items)
    for (const { id, candidates } of matches) {
      const decision = decisions?.[id]
      if (decision === 'separate') continue
      if (!decision || !candidates.includes(decision)) return { kind: 'matches', matches }
      replays.set(id, decision)
    }
    mappings.set(source, { version, mapping: { ...mapping } })
  }
  const summary = emptySummary()
  const ids: string[] = []
  for (const row of rows) {
    const id = replays.get(row.trace.id) ?? row.trace.id
    ids.push(id)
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
  const imports = new Map(workspace.imports).set(key, ids)
  return {
    kind: 'ready',
    summary,
    workspace: { items: [...items.values()], mappings, replays, imports },
  }
}
