export type Area = 'local' | 'demo'
type Counts = { loads: number; imports: number; practice?: number; reveals?: number }
const key = (area: Area) => 'faultbook.' + area + '.activity.v1'
let writeFailed = false

function valid(value: unknown, area: Area): value is Counts {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false
  const names = area === 'demo' ? ['loads', 'imports', 'practice', 'reveals'] : ['loads', 'imports']
  const entries = Object.entries(value)
  return (
    entries.length === names.length &&
    entries.every(
      ([name, count]) =>
        names.includes(name) &&
        Number.isSafeInteger(count) &&
        count >= 0 &&
        count < Number.MAX_SAFE_INTEGER,
    )
  )
}

export function readActivity(area: Area) {
  if (writeFailed) return 'unavailable'
  try {
    const raw = localStorage.getItem(key(area))
    if (raw === null) return 'off'
    const counts: unknown = JSON.parse(raw)
    return valid(counts, area) ? counts : 'unavailable'
  } catch (error) {
    if (error instanceof SyntaxError || error instanceof DOMException) return 'unavailable'
    throw error
  }
}

function save(area: Area, counts?: Counts) {
  try {
    if (counts) localStorage.setItem(key(area), JSON.stringify(counts))
    else localStorage.removeItem(key(area))
    writeFailed = false
  } catch (error) {
    if (!(error instanceof DOMException)) throw error
    writeFailed = true
  }
}

export function setCounting(area: Area, enabled: boolean, practicing: boolean) {
  const counts =
    area === 'demo'
      ? { loads: 1, practice: Number(practicing), reveals: 0, imports: 0 }
      : { loads: 1, imports: 0 }
  save(area, enabled ? counts : undefined)
  return readActivity(area)
}

export function countActivity(area: Area, event: keyof Counts) {
  const counts = readActivity(area)
  if (typeof counts !== 'object' || counts[event] === undefined) return
  counts[event] += 1
  save(area, counts)
}
