import { afterEach, expect, test, vi } from 'vitest'
import { accessProblem, createLocalApi } from '@/local/api'

afterEach(() => vi.unstubAllGlobals())

test('a save blocked by another one asks the reviewer to try again', async () => {
  vi.stubGlobal('fetch', async () => Response.json({ detail: 'project_busy' }, { status: 503 }))
  const failure = await createLocalApi('project', 'token')
    .listItems()
    .catch((error: unknown) => error)
  expect(accessProblem(failure)).toBe(
    'Another save is still running. Wait a moment, then try again.',
  )
})
