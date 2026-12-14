const jobKey = (project: string) => 'faultbook-local-import:' + project

function withTabStorage<T>(operation: (storage: Storage) => T): T | undefined {
  try {
    return operation(window.sessionStorage)
  } catch (error) {
    // Import remains usable in this view even if the browser blocks tab storage.
    if (!(error instanceof DOMException)) throw error
  }
}

export function readImportSession(project: string) {
  return withTabStorage((storage) => {
    const id = storage.getItem(jobKey(project))
    return id && id.length <= 128 ? id : undefined
  })
}

export function rememberImportSession(project: string, id?: string) {
  withTabStorage((storage) => {
    if (id) storage.setItem(jobKey(project), id)
    else storage.removeItem(jobKey(project))
  })
}
