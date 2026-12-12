import { execFile } from 'node:child_process'
import { cpus, totalmem } from 'node:os'
import { setTimeout as delay } from 'node:timers/promises'
import { promisify } from 'node:util'
import { chromium, type Page } from '@playwright/test'
import { preview } from 'vite'

const benchmark = {
  warmup: 12,
  trials: 3,
  actions: 200,
  limitMs: 200,
  memoryIntervalMs: 250,
  percentile: 95,
  timeoutMs: 3000,
  intervalMs: 115,
  structuralSpans: 4,
}

const groups = [
  {
    name: 'Typical',
    runs: [
      { id: 'grid/run-001', evidence: '0 rows' },
      { id: 'grid/run-002', evidence: '1 row' },
    ],
    calls: 2,
  },
  {
    name: 'Long',
    runs: [
      { id: 'grid/run-005', evidence: 'cluster 5?' },
      { id: 'grid/run-006', evidence: 'cluster 6?' },
    ],
    calls: 80,
  },
] as const

async function trial(page: Page, group: (typeof groups)[number], actions: number) {
  return page.evaluate(
    async ({ runs, calls, actions, settings }) => {
      const frame = () => new Promise(requestAnimationFrame)
      const timings: number[] = []
      for (let i = 0; i < actions; i++) {
        const offset = i % 2 === 0 ? 1 : 0
        const { id, evidence } = runs[offset]
        const button = document.getElementById(offset ? 'next' : 'previous')
        if (!button) throw new Error('Missing trace navigation')
        const before = performance.now()
        button.click()
        while (document.querySelector('main h1')?.textContent !== id) {
          if (performance.now() - before > settings.timeoutMs)
            throw new Error('Trace did not change')
          await frame()
        }
        const transcript = document.querySelector('[aria-label="Transcript"]')
        const rows = transcript?.querySelectorAll('button[id^="call-"]')
        if (
          rows?.length !== calls ||
          !transcript?.textContent?.includes(evidence) ||
          rows[0]!.getBoundingClientRect().top >= innerHeight ||
          document.querySelectorAll('[aria-label="Span tree"] a').length !==
            calls + settings.structuralSpans
        )
          throw new Error('Stale or incomplete evidence')
        await frame()
        const elapsed = performance.now() - before
        timings.push(elapsed)
        // Pace hash navigation separately from the measured interaction.
        await new Promise((resolve) =>
          setTimeout(resolve, Math.max(0, settings.intervalMs - elapsed)),
        )
      }
      const rank = Math.ceil((actions * settings.percentile) / 100)
      return timings.sort((a, b) => a - b)[rank - 1]!
    },
    { ...group, actions, settings: benchmark },
  )
}

const runProcess = promisify(execFile)

async function sampleMemory(pids: number[], signal: AbortSignal) {
  let peak = 0
  while (!signal.aborted) {
    await delay(benchmark.memoryIntervalMs)
    if (signal.aborted) break
    const { stdout } = await runProcess('ps', ['-o', 'rss=', '-p', pids.join(',')])
    peak = Math.max(peak, ...stdout.trim().split(/\s+/).map(Number))
  }
  return peak
}

async function measureNavigation(page: Page) {
  for (const group of groups) {
    const { id } = group.runs[0]
    await page.getByText(id, { exact: true }).click()
    await page.getByRole('heading', { name: id }).waitFor()
    await trial(page, group, benchmark.warmup)
    for (let i = 1; i <= benchmark.trials; i++) {
      const elapsed = await trial(page, group, benchmark.actions)
      console.log(group.name, i, `p${benchmark.percentile} (ms)`, elapsed.toFixed(1))
      if (elapsed > benchmark.limitMs) process.exitCode = 1
    }
    await page.getByText('Back to items').click()
  }
}

async function run(origin: string) {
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
    await page.goto(new URL('/#/items', origin).href)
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
    const sampling = new AbortController()
    const [, peak] = await Promise.all([
      measureNavigation(page).finally(() => sampling.abort()),
      sampleMemory(pids, sampling.signal),
    ])
    console.log('Peak sampled renderer RSS (MiB)', (peak / 1024).toFixed(1))
  } finally {
    await browser.close()
  }
}

const server = await preview({ preview: { host: '127.0.0.1', port: 4175, strictPort: true } })
try {
  const origin = server.resolvedUrls?.local[0]
  if (!origin) throw new Error('No local preview URL')
  await run(origin)
} finally {
  await server.close()
}
