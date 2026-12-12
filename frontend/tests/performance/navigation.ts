import { execFileSync } from 'node:child_process'
import { cpus, totalmem } from 'node:os'
import { chromium, type Page } from '@playwright/test'
import { preview } from 'vite'

const groups = [
  { name: 'Typical', start: 1, calls: 2 },
  { name: 'Long', start: 5, calls: 80 },
]

async function trial(page: Page, group: (typeof groups)[number], actions: number) {
  return page.evaluate(
    async ({ start, calls, actions }) => {
      const frame = () => new Promise(requestAnimationFrame)
      const timings: number[] = []
      for (let i = 0; i < actions; i++) {
        const index = start + (i % 2 === 0 ? 1 : 0)
        const id = 'grid/run-00' + index
        const button = document.getElementById(i % 2 === 0 ? 'next' : 'previous')
        if (!button) throw new Error('Missing trace navigation')
        const before = performance.now()
        button.click()
        while (document.querySelector('main h1')?.textContent !== id) {
          if (performance.now() - before > 3000) throw new Error('Trace did not change')
          await frame()
        }
        const transcript = document.querySelector('[aria-label="Transcript"]')
        const rows = transcript?.querySelectorAll('button[id^="call-"]')
        const evidence = calls === 2 ? (index === 1 ? '0 rows' : '1 row') : 'cluster ' + index + '?'
        if (
          rows?.length !== calls ||
          !transcript?.textContent?.includes(evidence) ||
          rows[0]!.getBoundingClientRect().top >= innerHeight ||
          document.querySelectorAll('[aria-label="Span tree"] a').length !== calls + 4
        )
          throw new Error('Stale or incomplete evidence')
        await frame()
        const elapsed = performance.now() - before
        timings.push(elapsed)
        // Pace hash navigation separately from the measured interaction.
        await new Promise((resolve) => setTimeout(resolve, Math.max(0, 115 - elapsed)))
      }
      return timings.sort((a, b) => a - b)[Math.ceil(actions * 0.95) - 1]!
    },
    { ...group, actions },
  )
}

async function run() {
  const browser = await chromium.launch({ channel: 'chromium' })
  try {
    const page = await browser.newPage({ viewport: { width: 1360, height: 840 } })
    const session = await browser.newBrowserCDPSession()
    console.log(
      cpus()[0]?.model,
      totalmem() / 2 ** 30,
      'GiB',
      process.version,
      'Chromium',
      browser.version(),
    )
    await page.goto('http://127.0.0.1:4175/#/items')
    await page.getByText('No executions yet').waitFor()
    console.log(
      'Cold Items (ms)',
      await page.evaluate(async () => {
        await document.fonts.ready
        await new Promise(requestAnimationFrame)
        return performance.now()
      }),
    )
    await page.getByText('Import examples').click()
    await page.getByText('fleet.json').click()
    await page.getByText('Validate full file').click()
    await page.getByText('Simulate import').click()
    await page.getByText('View items').click()
    await page.getByText('1000 of 1000 executions').waitFor()
    await page.context().setOffline(true)
    const { processInfo } = await session.send('SystemInfo.getProcessInfo')
    const pids = processInfo.filter((row) => row.type === 'renderer').map((row) => row.id)
    let peak = 0
    const sample = setInterval(() => {
      const rss = execFileSync('ps', ['-o', 'rss=', '-p', pids.join(',')], { encoding: 'utf8' })
      peak = Math.max(peak, ...rss.trim().split(/\s+/).map(Number))
    }, 250)
    try {
      for (const group of groups) {
        const id = 'grid/run-00' + group.start
        await page.getByText(id, { exact: true }).click()
        await page.getByRole('heading', { name: id }).waitFor()
        await trial(page, group, 12)
        for (let i = 1; i <= 3; i++) {
          const p95 = await trial(page, group, 200)
          console.log(group.name, i, 'p95 (ms)', p95.toFixed(1))
          if (p95 > 200) process.exitCode = 1
        }
        await page.getByText('Back to items').click()
      }
    } finally {
      clearInterval(sample)
    }
    console.log('Peak sampled renderer RSS (MiB)', (peak / 1024).toFixed(1))
  } finally {
    await browser.close()
  }
}

const server = await preview({ preview: { host: '127.0.0.1', port: 4175, strictPort: true } })
try {
  await run()
} finally {
  await server.close()
}
