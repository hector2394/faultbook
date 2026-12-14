import process from 'node:process'
import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from '@playwright/test'

const port = 4180
const baseURL = `http://127.0.0.1:${port}`

// The launcher and test workers share only this owner-readable, disposable handoff.
const accessFile = fileURLToPath(
  new URL(`./node_modules/.faultbook-playwright-access-${port}`, import.meta.url),
)
process.env.FAULTBOOK_TEST_ACCESS_FILE = accessFile

export default defineConfig({
  testDir: './tests/browser-local',
  forbidOnly: true,
  retries: 0,
  workers: 1,
  use: {
    baseURL,
    browserName: 'chromium',
    channel: 'chromium',
    serviceWorkers: 'block',
  },
  webServer: {
    command: `node tests/browser-local/serve.mjs ${port}`,
    url: baseURL,
    reuseExistingServer: false,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5000 },
  },
})
