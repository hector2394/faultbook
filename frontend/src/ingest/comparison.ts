import { fields, type Item, type Match, type Workspace } from './display'

function mappedValues(item: Item) {
  const { trace } = item
  return {
    [fields.input]: trace.question,
    [fields.inputId]: trace.inputId,
    [fields.response]: trace.answer,
    [fields.reference]: item.reference,
    [fields.evidence]: trace.calls.length ? JSON.stringify(trace.calls, null, 2) : undefined,
    [fields.metadata]: item.metadata,
    [fields.error]: item.error,
    [fields.missing]: item.outcome === 'Missing' ? 'Yes' : undefined,
  }
}

function compareProjection(previous: Item, incoming: Item) {
  const prior = previous.projection
  if (!prior || !incoming.projection) throw new Error('Missing simulation mapping.')
  const before = mappedValues(previous)
  const after = mappedValues(incoming)
  const values: Record<string, string> = {}
  let enriched = false
  for (const [field, value] of Object.entries(before)) {
    if (value === after[field]) continue
    if (value != null) values[field] = value
    else enriched = true
  }
  const item: Item = {
    ...incoming,
    trace: { ...incoming.trace, id: previous.trace.id },
    projection: {
      ...incoming.projection,
      producerId: prior.producerId ?? incoming.projection.producerId,
    },
    revisions: previous.revisions,
  }
  if (Object.keys(values).length) {
    const revision = { batch: prior.batch, version: prior.version, values }
    item.revisions = [...(previous.revisions ?? []), revision]
    return { item, outcome: 'conflicting' as const }
  }
  return { item, outcome: enriched ? ('enriched' as const) : ('unchanged' as const) }
}

export function compareItems(previous: Item, incoming: Item) {
  const batches = [...new Set([...previous.batches, ...incoming.batches])]
  if (incoming.projection) return compareProjection(previous, { ...incoming, batches })
  const item = { ...previous, batches }
  if (previous.trace.answer !== incoming.trace.answer && !previous.conflict) {
    item.conflict = { batch: incoming.batches[0]!, answer: incoming.trace.answer ?? 'No response' }
    return { item, outcome: 'conflicting' as const }
  }
  if (!previous.trace.cost && incoming.trace.cost) {
    item.trace = { ...previous.trace, cost: incoming.trace.cost }
    return { item, outcome: 'enriched' as const }
  }
  return { item, outcome: 'unchanged' as const }
}

// In these examples a shared prompt suggests a match. Only a reviewer can link it.
function prompt(item: Item) {
  return item.trace.question
    .split('\n')
    .at(-1)
    ?.replace(/^User · /, '')
}

export function possibleMatches(rows: Item[], workspace: Workspace, known: Map<string, Item>) {
  const matches: Match[] = []
  const priorRows = workspace.items.filter((item) => item.projection)
  for (const row of rows) {
    const { id, question } = row.trace
    if (known.has(id) || workspace.replays?.has(id)) continue
    const candidates = priorRows
      .filter(
        (other) =>
          other.source === row.source &&
          (!row.projection?.producerId || !other.projection?.producerId) &&
          prompt(other) === prompt(row),
      )
      .map((other) => other.trace.id)
    if (candidates.length) matches.push({ id, question, candidates })
  }
  return matches
}
