import { useEffect, useState } from 'react'
import { LocalApiError, accessProblem } from './api'

type Result<T> =
  | { kind: 'ready'; value: T }
  | { kind: 'missing' | 'over-budget' }
  | { kind: 'error'; message?: string }

export function useLocalRead<T>(read: (signal: AbortSignal) => Promise<T>) {
  const [result, setResult] = useState<Result<T>>()
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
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
          setResult({ kind: 'error', message: accessProblem(error) })
        }
      },
    )
    return () => controller.abort()
  }, [read])
  return result
}
