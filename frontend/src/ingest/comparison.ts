import { fields, type Evidence, type Item, type Match, type Workspace } from './display'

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

function captureEvidence({
  trace,
  inputGroupId,
  provisionalInput,
  spans,
  outcome,
  projection,
  reference,
  error,
  metadata,
}: Item): Evidence {
  return {
    trace,
    inputGroupId,
    provisionalInput,
    spans,
    outcome,
    projection,
    reference,
    error,
    metadata,
  }
}

function compareProjection(previous: Item, incoming: Item) {
  const prior = previous.projection
  if (!prior || !incoming.projection) throw new Error('Missing simulation mapping.')
  const before = mappedValues(previous)
  const after = mappedValues(incoming)
  const values: Record<string, string> = {}
  let conflicting = false
  for (const [field, value] of Object.entries(before)) {
    if (value === after[field]) continue
    if (value != null) conflicting = true
    values[field] = value ?? 'Unmapped'
  }
  const changed = Object.keys(values).length > 0
  const item: Item = {
    ...incoming,
    roles: previous.roles,
    batches: previous.batches,
    trace: { ...incoming.trace, id: previous.trace.id },
    projection: {
      ...(changed ? incoming.projection : prior),
      producerId: prior.producerId ?? incoming.projection.producerId,
    },
    revisions: previous.revisions,
    resolution:
      changed && previous.resolution
        ? { ...previous.resolution, needsReview: true }
        : previous.resolution,
  }
  if (changed) {
    const revision = {
      batch: prior.batch,
      version: prior.version,
      conflicting,
      values,
      evidence: captureEvidence(previous),
    }
    item.revisions = [...(previous.revisions ?? []), revision]
  }
  if (conflicting) return { item, outcome: 'conflicting' as const }
  return { item, outcome: changed ? ('enriched' as const) : ('unchanged' as const) }
}

function sameResult(a: Evidence, b: Evidence) {
  return (
    a.inputGroupId === b.inputGroupId &&
    a.trace.answer === b.trace.answer &&
    a.outcome === b.outcome &&
    a.error === b.error &&
    JSON.stringify(a.trace.calls) === JSON.stringify(b.trace.calls) &&
    JSON.stringify(a.spans) === JSON.stringify(b.spans)
  )
}

function captureBatch(item: Item) {
  return { ...captureEvidence(item), batch: item.batches[0]! }
}

export function compareItems(previous: Item, incoming: Item) {
  if (incoming.projection) return compareProjection(previous, incoming)
  const prior = previous.batchHistory
  const versions = prior?.versions ?? [captureBatch(previous)]
  const next = captureBatch(incoming)
  const changed = !versions.some((version) => sameResult(version, next))
  const conflicting = changed || !!prior?.conflicting
  const batchHistory = { conflicting, versions: [...versions, next] }
  if (conflicting) {
    // The original unversioned tree stays attached to the first batch.
    const item: Item = { ...previous, ...versions[0], batch: undefined, batchHistory }
    if (changed && previous.resolution)
      item.resolution = { ...previous.resolution, needsReview: true }
    return { item, outcome: changed ? ('conflicting' as const) : ('unchanged' as const) }
  }
  const enriched = !previous.trace.cost && !!next.trace.cost
  const evidence = enriched ? next : { batch: previous.batch ?? versions[0]!.batch }
  const item = { ...previous, ...evidence, batchHistory }
  return { item, outcome: enriched ? ('enriched' as const) : ('unchanged' as const) }
}

export function possibleMatches(rows: Item[], workspace: Workspace, known: Map<string, Item>) {
  const matches: Match[] = []
  const priorRows = workspace.items.filter((item) => item.projection)
  for (const row of rows) {
    const { id, question } = row.trace
    if (known.has(id) || workspace.replays?.has(id)) {
      const producer = row.projection?.producerId
      if (producer) {
        const candidates = priorRows
          .filter(
            (other) => other.source === row.source && other.projection?.producerId === producer,
          )
          .map((other) => other.trace.id)
        if (candidates.length > 1) matches.push({ id, question, candidates })
      }
      continue
    }
    const candidates = priorRows
      .filter(
        (other) =>
          other.source === row.source &&
          (!row.projection?.producerId || !other.projection?.producerId) &&
          other.projection?.matchKey === row.projection?.matchKey,
      )
      .map((other) => other.trace.id)
    if (candidates.length) matches.push({ id, question, candidates })
  }
  return matches
}
