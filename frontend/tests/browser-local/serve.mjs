import console from 'node:console'
import { spawn } from 'node:child_process'
import { mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import process from 'node:process'
import { createInterface } from 'node:readline'
import { fileURLToPath, URL } from 'node:url'

const port = process.argv[2]
const accessFile = process.env.FAULTBOOK_TEST_ACCESS_FILE
if (!port || !accessFile) throw new Error('Missing local browser test configuration')

const home = mkdtempSync(join(realpathSync(tmpdir()), 'faultbook-browser-'))
const root = fileURLToPath(new URL('../../../', import.meta.url))
const service = spawn(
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
    'acceptance',
    '--port',
    port,
    '--frontend',
    'frontend/dist',
  ],
  { cwd: root, stdio: ['ignore', 'pipe', 'inherit'] },
)

let handedOff = false
let handoffFailed = false
const lines = createInterface({ input: service.stdout })
lines.on('line', (line) => {
  const prefix = `Faultbook local: http://127.0.0.1:${port}/`
  if (!line.startsWith(prefix)) return
  const fragment = line.slice(prefix.length)
  try {
    if (!/^#access=[A-Za-z0-9_-]{43}$/.test(fragment)) throw new Error()
    writeFileSync(accessFile, fragment, { flag: 'wx', mode: 0o600 })
    handedOff = true
  } catch {
    handoffFailed = true
    console.error('Could not hand off local browser access.')
    service.kill('SIGTERM')
  }
})

process.once('SIGINT', () => service.kill('SIGINT'))
process.once('SIGTERM', () => service.kill('SIGTERM'))
service.once('error', (error) => console.error(error.message))
service.once('close', (code) => {
  if (handedOff) rmSync(accessFile, { force: true })
  rmSync(home, { recursive: true, force: true })
  process.exitCode = handoffFailed ? 1 : (code ?? 1)
})
