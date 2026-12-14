import { useEffect, useState } from 'react'
import { LocalApiError, accessProblem } from './api'

type Result<T> =
  | { kind: 'ready'; value: T }
  | { kind: 'missing' | 'over-budget' }
  | { kind: 'error'; message?: string }

export function useLocalRead<T>(read: () => Promise<T>) {
  const [result, setResult] = useState<Result<T>>()
  useEffect(() => {
    let current = true
    void read().then(
      (value) => {
        if (current) setResult({ kind: 'ready', value })
      },
      (error: unknown) => {
        if (!current) return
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
    return () => {
      current = false
    }
  }, [read])
  return result
}
