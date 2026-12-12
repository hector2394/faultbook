import type { Selection, Workspace } from './display'

// Each synthetic example stands for one fixed file within a source.
export function fileKey({ source, example }: Selection) {
  return JSON.stringify([source, example])
}

export function confirmAggregate(workspace: Workspace, selection: Selection): Workspace {
  const aggregateRoles = new Map(workspace.aggregateRoles)
  const key = fileKey(selection)
  aggregateRoles.set(key, new Set(aggregateRoles.get(key)).add(selection.role))
  return { ...workspace, aggregateRoles }
}
