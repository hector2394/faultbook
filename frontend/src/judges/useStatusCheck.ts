import { useCallback, useRef } from 'react'
import { accessProblem, LocalApiError } from '@/local/api'

type Job = { id: number; total: number }

export function outcomeUnknown(error: unknown) {
  return !(error instanceof LocalApiError) || (error.status >= 500 && !accessProblem(error))
}

export function judgeProblem(error: unknown, fallback: string) {
  return (
    accessProblem(error) ?? (error instanceof LocalApiError ? error.problem : undefined) ?? fallback
  )
}

export function useStatusCheck() {
  const previous = useRef<number | undefined>(undefined)
  return useCallback(
    (read: (signal: AbortSignal) => void, job: Job | undefined, local: boolean) => {
      const controller = new AbortController()
      // Allow 3 ms per local input on the first poll, up to the regular interval.
      const delay =
        local && job && previous.current !== job.id
          ? Math.min(500, Math.max(100, 3 * job.total))
          : 500
      function check() {
        if (job && document.hidden) {
          document.addEventListener('visibilitychange', check, {
            once: true,
            signal: controller.signal,
          })
          return
        }
        previous.current = job?.id
        read(controller.signal)
      }
      const timer = window.setTimeout(check, job ? delay : 0)
      return () => {
        controller.abort()
        clearTimeout(timer)
      }
    },
    [],
  )
}
