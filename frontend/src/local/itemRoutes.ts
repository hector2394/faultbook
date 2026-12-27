export function itemHref(project: string, id: string) {
  return '#/items/' + encodeURIComponent(project) + '/' + encodeURIComponent(id)
}

export function versionHref(project: string, id: string, entry: string) {
  return itemHref(project, id) + '/versions/' + encodeURIComponent(entry)
}

export function reviewHref(project: string, id: string) {
  return itemHref(project, id) + '/review'
}

const unavailable = { kind: 'unavailable' } as const
const imageRoute = /^#\/images\/([a-f0-9]{32})\/([a-f0-9]{32})(?:\/([a-f0-9]{32}))?$/
const itemRoute = /^#\/items\/([^/]+)\/([^/]+)(?:\/(review)|\/versions\/([^/]+))?$/

function routePart(encoded: string) {
  const part = decodeURIComponent(encoded)
  return part.includes('/') ? undefined : part
}

function readRoute(hash: string, project: string) {
  if (!hash || hash === '#/items') return { kind: 'items' } as const
  if (hash === '#/import') return { kind: 'import' } as const
  if (hash === '#/compare') return { kind: 'compare' } as const
  if (hash === '#/regressions') return { kind: 'regressions' } as const
  if (hash === '#/verdicts') return { kind: 'verdicts' } as const
  if (hash === '#/images') return { kind: 'images' } as const
  const image = imageRoute.exec(hash)
  if (image && image[1] === project && image[2])
    return { kind: 'images', batch: image[2], item: image[3] } as const
  const match = itemRoute.exec(hash)
  if (!match?.[1] || !match[2]) return unavailable
  try {
    const id = routePart(match[2])
    if (routePart(match[1]) !== project || !id) return unavailable
    if (match[3]) return { kind: 'review', id } as const
    if (!match[4]) return { kind: 'execution', id } as const
    const entry = routePart(match[4])
    return entry ? ({ kind: 'version', id, entry } as const) : unavailable
  } catch (error) {
    if (!(error instanceof URIError)) throw error
    return unavailable
  }
}

export function readLocalRoute(
  hash: string,
  project: string,
  mode: 'local' | 'read-only' = 'local',
) {
  if (mode === 'read-only' && hash === '#/report') return { kind: 'report' } as const
  const route = readRoute(hash, project)
  if (mode === 'read-only' && route.kind !== 'items' && route.kind !== 'execution') {
    return unavailable
  }
  return route
}
