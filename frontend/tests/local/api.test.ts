import { afterEach, expect, test, vi } from 'vitest'
import { accessProblem, createLocalApi, createReadOnlyApi } from '@/local/api'

afterEach(() => vi.unstubAllGlobals())

test('leaving a page cancels outstanding workspace and demo reads', async () => {
  vi.stubGlobal('fetch', async (path: string, init: RequestInit) => {
    const request = new Request('http://localhost' + path, init)
    await Promise.resolve()
    request.signal.throwIfAborted()
    return Response.json({})
  })
  const api = createLocalApi('project', 'token')
  const demo = createReadOnlyApi()
  const controller = new AbortController()
  const { signal } = controller
  const reads = [
    api.searchItems({ search: 'meter', page: 0, filter: 'all' }, signal),
    api.getEvidenceHistory('1', signal),
    api.getHistoricalEvidence('1', '2', signal),
    api.getEvidenceReview('1', signal),
    api.updateReview({ kind: 'open' }, signal),
    api.updateJudge({ kind: 'inspect', mode: 1, rubric: 1 }, signal),
    api.updateBlindTest({ kind: 'list', mode: 1 }, signal),
    api.updateBudget({ kind: 'read' }, signal),
    demo.getReport(signal),
    demo.listItems(signal),
  ]
  controller.abort()
  await Promise.all(reads.map((read) => expect(read).rejects.toMatchObject({ name: 'AbortError' })))
})

test('a slow project inspection can finish after an ordinary read times out', async () => {
  vi.useFakeTimers()
  const timer = vi.spyOn(AbortSignal, 'timeout').mockImplementation((ms) => {
    const controller = new AbortController()
    setTimeout(() => controller.abort(), ms)
    return controller.signal
  })
  vi.stubGlobal('fetch', async (_path: string, init: RequestInit) => {
    await new Promise((resolve) => setTimeout(resolve, 20_000))
    init.signal?.throwIfAborted()
    return Response.json({ loaded: true })
  })
  try {
    const api = createLocalApi('project', 'token')
    const responses = Promise.allSettled([
      api.getItem('1'),
      api.updateJudge({ kind: 'inspect', mode: 1, rubric: 1 }, new AbortController().signal),
      api.updateBlindTest({ kind: 'list', mode: 1 }),
    ])
    await vi.advanceTimersByTimeAsync(20_000)
    expect(await responses).toMatchObject([
      { status: 'rejected', reason: { name: 'AbortError' } },
      { status: 'fulfilled', value: { loaded: true } },
      { status: 'fulfilled', value: { loaded: true } },
    ])
  } finally {
    timer.mockRestore()
    vi.useRealTimers()
  }
})

test('a save blocked by another one asks the reviewer to try again', async () => {
  vi.stubGlobal('fetch', async () => Response.json({ detail: 'project_busy' }, { status: 503 }))
  const failure = await createLocalApi('project', 'token')
    .listItems()
    .catch((error: unknown) => error)
  expect(accessProblem(failure)).toBe(
    'Another save is still running. Wait a moment, then try again.',
  )
})
