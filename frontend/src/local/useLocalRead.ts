import { useEffect, useState } from 'react'
import { LocalApiError, accessProblem, projectBusyNotice } from './api'

type Result<T> =
  | { kind: 'ready'; value: T }
  | { kind: 'missing' | 'over-budget' }
  | { kind: 'error'; message?: string; retry?: () => void; focusRetry: boolean }

export function useLocalRead<T>(read: (signal: AbortSignal) => Promise<T>) {
  const [repeat, setRepeat] = useState<{ read: typeof read }>()
  const attempt = repeat?.read === read ? repeat : read
  const [response, setResponse] = useState<{
    attempt: typeof attempt
    result: Result<T>
  }>()
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    function setResult(result: Result<T>) {
      setResponse({ attempt, result })
    }
    void read(signal).then(
      (value) => {
        if (!signal.aborted) setResult({ kind: 'ready', value })
      },
      (error: unknown) => {
        if (signal.aborted) return
        if (error instanceof LocalApiError && error.status === 404) {
          setResult({ kind: 'missing' })
        } else if (
          error instanceof LocalApiError &&
          error.status === 413 &&
          error.problem === 'item_evidence_unavailable'
        ) {
          setResult({ kind: 'over-budget' })
        } else {
          const message = accessProblem(error)
          const transient =
            !(error instanceof LocalApiError) ||
            message === projectBusyNotice ||
            (!message && error.status >= 500)
          setResult({
            kind: 'error',
            message,
            retry: transient ? () => setRepeat({ read }) : undefined,
            focusRetry: attempt !== read,
          })
        }
      },
    )
    return () => controller.abort()
  }, [read, attempt])
  return response?.attempt === attempt ? response.result : undefined
}
