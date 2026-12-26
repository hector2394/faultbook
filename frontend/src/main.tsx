import { StrictMode } from 'react'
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

async function loadWorkspace() {
  const [{ accessNotice, createLocalApi, createReadOnlyApi }, { LocalApp }] = await Promise.all([
    import('./local/api'),
    import('./local/LocalApp'),
  ])
  const project = document.querySelector('meta[name="faultbook-project"]')?.getAttribute('content')
  let connection: WorkspaceConnection | undefined
  if (mode === 'read-only' && project) {
    connection = { mode, project, api: createReadOnlyApi() }
  } else if (mode === 'local' && project && token) {
    connection = { mode, project, api: createLocalApi(project, token) }
    countActivity('local', 'loads')
  }
  if (!connection) {
    return (
      <p role="alert" className="p-6">
        {mode === 'local' ? accessNotice : 'Example unavailable'}
      </p>
    )
  }
  return <LocalApp {...connection} />
}

const app = createRoot(root)
if (packaged) {
  app.render(
    <p role="status" className="p-6">
      Loading workspace…
    </p>,
  )
  void loadWorkspace().then(
    (workspace) => app.render(<StrictMode>{workspace}</StrictMode>),
    () =>
      app.render(
        <p role="alert" className="p-6">
          Could not load the workspace. Reload this page to try again.
        </p>,
      ),
  )
} else if (mode === undefined) {
  app.render(
    <StrictMode>
      <App sample={sample} ingest={fixture} />
    </StrictMode>,
  )
} else {
  app.render(
    <p role="alert" className="p-6">
      Example unavailable
    </p>,
  )
}
