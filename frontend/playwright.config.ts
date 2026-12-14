import { defineConfig } from '@playwright/test'

import { projectSite, rootSite } from './tests/browser/sitePaths'

export default defineConfig({
  testDir: './tests/browser',
  forbidOnly: true,
  retries: 0,
  workers: 2,
  use: {
    baseURL: rootSite.href,
    viewport: { width: 1360, height: 840 },
    colorScheme: 'light',
    serviceWorkers: 'block',
  },
  projects: [
    { name: 'chromium', use: { browserName: 'chromium', channel: 'chromium' } },
    { name: 'webkit', use: { browserName: 'webkit' } },
  ],
  webServer: [rootSite, projectSite].map((site) => ({
    command: `npm run preview -- --port ${site.port} --strictPort --base ${site.pathname}`,
    url: site.href,
    reuseExistingServer: false,
  })),
})
