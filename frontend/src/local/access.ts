const key = 'faultbook-local-access'
const accessFragment = /^#access=([A-Za-z0-9_-]{43})$/
const accessToken = /^[A-Za-z0-9_-]{43}$/

export function readLocalAccess() {
  const { location, history } = window
  if (location.hash.startsWith('#access=')) {
    const token = accessFragment.exec(location.hash)?.[1]
    history.replaceState(null, '', '#/items')
    try {
      if (token) window.sessionStorage.setItem(key, token)
      else window.sessionStorage.removeItem(key)
    } catch (error) {
      // The token still works in this page when private browsing blocks storage.
      if (!(error instanceof DOMException)) throw error
    }
    return token
  }
  try {
    const stored = window.sessionStorage.getItem(key)
    return stored && accessToken.test(stored) ? stored : undefined
  } catch (error) {
    if (!(error instanceof DOMException)) throw error
  }
}
