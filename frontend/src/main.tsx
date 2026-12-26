import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/geist'
import '@fontsource-variable/geist-mono'
import './index.css'
import { App } from './App'
import { countActivity } from './layout/activity'
import { fixture } from './ingest/fixture'
import { sample } from './fixtures/sample'
import { readLocalAccess } from './local/access'
import type { WorkspaceConnection } from './local/api'

const root = document.getElementById('root')
if (!root) throw new Error('Missing application root.')
const mode = document.querySelector('meta[name="faultbook-mode"]')?.getAttribute('content')
const packaged = mode === 'local' || mode === 'read-only'
const token = mode === 'local' ? readLocalAccess() : undefined
if (mode === undefined) countActivity('demo', 'loads')
if (mode === 'local') {
  window.addEventListener('hashchange', () => {
    if (window.location.hash.startsWith('#access=')) window.location.reload()
  })
}

const LocalWorkspace = lazy(async () => {
  const { accessNotice, createLocalApi, createReadOnlyApi } = await import('./local/api')
  const project = document.querySelector('meta[name="faultbook-project"]')?.getAttribute('content')
  let connection: WorkspaceConnection | undefined
  if (mode === 'read-only' && project) {
    connection = { mode, project, api: createReadOnlyApi() }
  } else if (mode === 'local' && project && token) {
    connection = { mode, project, api: createLocalApi(project, token) }
    countActivity('local', 'loads')
  }
  if (!connection) {
    return {
      default: () => (
        <p role="alert" className="p-6">
          {mode === 'local' ? accessNotice : 'Example unavailable'}
        </p>
      ),
    }
  }
  const { LocalApp } = await import('./local/LocalApp')
  const workspace = connection
  return { default: () => <LocalApp {...workspace} /> }
})

createRoot(root).render(
  <StrictMode>
    {packaged ? (
      <Suspense fallback={<p role="status">Loading workspace…</p>}>
        <LocalWorkspace />
      </Suspense>
    ) : mode === undefined ? (
      <App sample={sample} ingest={fixture} />
    ) : (
      <p role="alert" className="p-6">
        Example unavailable
      </p>
    )}
  </StrictMode>,
)
