import { spawn, type ChildProcess } from 'node:child_process'
import { mkdtemp, realpath, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { createInterface } from 'node:readline'
import { setTimeout as delay } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { expect, test as base } from '@playwright/test'

const root = fileURLToPath(new URL('../../../', import.meta.url))
const host = '127.0.0.1'

type RecoveryService = {
  home: string
  origin: string
  access: () => string
  restart: () => Promise<void>
}

async function freePort() {
  const reservation = createServer()
  await new Promise<void>((resolve, reject) => {
    reservation.once('error', reject)
    reservation.listen(0, host, resolve)
  })
  const address = reservation.address()
  await new Promise<void>((resolve, reject) => {
    reservation.close((error) => (error ? reject(error) : resolve()))
  })
  if (!address || typeof address === 'string') throw new Error('No loopback port available')
  return address.port
}

function within<T>(promise: Promise<T>, ms: number, message: string): Promise<T> {
  const deadline = delay(ms, undefined, { ref: false }).then(() => {
    throw new Error(message)
  })
  return Promise.race([promise, deadline])
}

function signalGroup(child: ChildProcess, signal: NodeJS.Signals) {
  if (!child.pid || child.exitCode !== null || child.signalCode !== null) return
  try {
    process.kill(-child.pid, signal)
  } catch (error) {
    if (!(error instanceof Error && 'code' in error && error.code === 'ESRCH')) throw error
  }
}

async function stopChild(child: ChildProcess, closed: Promise<void>) {
  signalGroup(child, 'SIGTERM')
  try {
    await within(closed, 5000, 'Local test service did not stop gracefully')
  } catch {
    signalGroup(child, 'SIGKILL')
    await within(closed, 5000, 'Local test service could not be stopped')
  }
}

async function accessFragment(lines: AsyncIterable<string>, origin: string) {
  const prefix = 'Faultbook local: ' + origin + '/'
  for await (const line of lines) {
    if (!line.startsWith(prefix)) continue
    const fragment = line.slice(prefix.length)
    if (/^#access=[A-Za-z0-9_-]{43}$/.test(fragment)) return fragment
    break
  }
  throw new Error('The local test service did not provide an access handoff')
}

async function isServing(origin: string) {
  try {
    return (await fetch(origin, { signal: AbortSignal.timeout(1000) })).ok
  } catch {
    return false
  }
}

async function startService(home: string, port: number, origin: string) {
  const child = spawn(
    'uv',
    [
      'run',
      '--offline',
      '--locked',
      'python',
      '-m',
      'tests.judges.serve_with_stub',
      '--home',
      home,
      '--project',
      'recovery',
      '--port',
      String(port),
      '--frontend',
      'frontend/dist',
    ],
    // Isolate uv and its service so teardown signals only the test process group.
    { cwd: root, detached: true, stdio: ['ignore', 'pipe', 'inherit'] },
  )
  const closed = new Promise<void>((resolve) => child.once('close', () => resolve()))
  const lines = createInterface({ input: child.stdout })
  child.once('error', () => lines.close())
  try {
    const fragment = await within(
      accessFragment(lines, origin),
      10_000,
      'Local service did not start',
    )
    await expect.poll(() => isServing(origin), { timeout: 10_000 }).toBe(true)
    return { fragment, stop: () => stopChild(child, closed) }
  } catch (error) {
    await stopChild(child, closed)
    throw error
  } finally {
    lines.close()
  }
}

export const test = base.extend<{ recovery: RecoveryService }>({
  recovery: async ({ baseURL }, use) => {
    if (!baseURL || new URL(baseURL).hostname !== host) throw new Error('Expected loopback config')
    const home = await mkdtemp(join(await realpath(tmpdir()), 'faultbook-recovery-'))
    let current: Awaited<ReturnType<typeof startService>> | undefined
    try {
      const port = await freePort()
      const origin = 'http://' + host + ':' + port
      current = await startService(home, port, origin)
      await use({
        home,
        origin,
        access() {
          if (!current) throw new Error('No active recovery service')
          return current.fragment
        },
        async restart() {
          await current?.stop()
          current = undefined
          current = await startService(home, port, origin)
        },
      })
    } finally {
      await current?.stop()
      await rm(home, { recursive: true, force: true })
    }
  },
})
