import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@fontsource-variable/geist'
import '@fontsource-variable/geist-mono'
import './index.css'
import { App } from './App'
import { fixture } from './ingest/fixture'
import { sample } from './fixtures/sample'

const root = document.getElementById('root')
if (!root) throw new Error('Missing application root.')
createRoot(root).render(
  <StrictMode>
    <App sample={sample} ingest={fixture} />
  </StrictMode>,
)
