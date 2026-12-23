export const pages = ['Outcome', 'Failure modes', 'Group notes', 'Judges', 'Blind tests']

type Preferences = {
  page: string
  active: number
  positions: Record<number, string>
  filters: Record<number, string>
}

function validEntries(value: unknown, matches: (text: string) => boolean) {
  return (
    !!value &&
    typeof value === 'object' &&
    !Array.isArray(value) &&
    Object.entries(value).every(
      ([key, text]) => /^(0|[1-9]\d*)$/.test(key) && typeof text === 'string' && matches(text),
    )
  )
}

function valid(value: unknown): value is Preferences {
  if (!value || typeof value !== 'object') return false
  const view = value as Partial<Preferences>
  return (
    typeof view.page === 'string' &&
    pages.includes(view.page) &&
    typeof view.active === 'number' &&
    Number.isSafeInteger(view.active) &&
    view.active >= 0 &&
    validEntries(view.positions, (id) => !id || /^[a-f0-9]{32}$/.test(id)) &&
    validEntries(view.filters, (name) => ['All', 'Untouched', 'Deferred', 'Done'].includes(name))
  )
}

export function readPreferences(project: string) {
  try {
    const raw = localStorage.getItem('review.' + project)
    if (raw === null) return undefined
    const saved: unknown = JSON.parse(raw)
    return valid(saved) ? saved : null
  } catch (error) {
    if (error instanceof SyntaxError || error instanceof DOMException) return null
    throw error
  }
}

export function savePreferences(project: string, view: Preferences) {
  try {
    localStorage.setItem('review.' + project, JSON.stringify(view))
    return true
  } catch (error) {
    if (error instanceof DOMException) return false
    throw error
  }
}
