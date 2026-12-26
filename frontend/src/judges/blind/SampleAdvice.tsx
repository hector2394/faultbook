import { useEffect, useState } from 'react'
import { accessProblem, type LocalApi } from '@/local/api'

type Plan = LocalApi['planBlindTest']
type Size = Awaited<ReturnType<Plan>>
type Estimate = { key: string; size: Size } | { key: string; problem: string }

export function useSamplePlan(plan: Plan, available: number) {
  const [values, setValues] = useState({ misses: '', alarms: '' })
  const [estimate, setEstimate] = useState<Estimate>()
  const key = [values.misses, values.alarms, available].join('/')
  const valid = Object.values(values).every((v) => v !== '' && Number(v) >= 0 && Number(v) <= 100)
  useEffect(() => {
    if (!valid) return
    let current = true
    const timer = window.setTimeout(() => {
      void plan({
        miss_limit: Number(values.misses) / 100,
        false_alarm_limit: Number(values.alarms) / 100,
        available,
      })
        .then((size) => {
          if (current) setEstimate({ key, size })
        })
        .catch((error: unknown) => {
          if (current)
            setEstimate({
              key,
              problem:
                accessProblem(error) ??
                'Sample size unavailable. Check your limits before starting.',
            })
        })
    }, 120)
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [key, valid, values, available, plan])
  const result = valid && estimate?.key === key ? estimate : undefined
  return {
    result,
    pending: valid && !result,
    change: (field: keyof typeof values, value: string) =>
      setValues((old) => ({ ...old, [field]: value })),
  }
}

function needed(count: Size['failures'], label: string) {
  if (typeof count === 'number')
    return count + ' ' + label + (count === 1 ? '' : label === 'pass' ? 'es' : 's')
  return 'more than 9 quadrillion ' + (label === 'pass' ? 'passes' : 'failures')
}

export function SampleAdvice({
  result,
  pending,
  available,
}: {
  result?: Estimate
  pending: boolean
  available: number
}) {
  if (!result)
    return (
      <p className="text-secondary" role="status">
        {pending
          ? 'Checking sample size…'
          : 'Enter both limits to see the smallest possible sample.'}
      </p>
    )
  if ('problem' in result)
    return (
      <p role="alert" className="text-warning">
        {result.problem}
      </p>
    )
  const { failures, passes, fits } = result.size
  const zero = failures === 'infinite' || passes === 'infinite'
  return (
    <div role="status" className="space-y-1">
      {zero ? (
        <p className="text-warning">
          No finite sample can establish a 0% error rate.
          {typeof failures === 'number' &&
            ' The miss limit needs at least ' + needed(failures, 'failure') + '.'}
          {typeof passes === 'number' &&
            ' The false alarm limit needs at least ' + needed(passes, 'pass') + '.'}
        </p>
      ) : (
        <p>
          Even with zero errors, the 95% intervals need at least {needed(failures, 'failure')} and{' '}
          {needed(passes, 'pass')}.
        </p>
      )}
      {fits ? (
        <p className="text-secondary">
          The class mix is still unknown. A random draw, both classes and complete verdicts are
          needed to judge both limits.
        </p>
      ) : (
        <p className="text-warning">
          {available} {available === 1 ? 'input' : 'inputs'} cannot meet both limits. You can still
          run a descriptive test. It uses up these inputs.
        </p>
      )}
    </div>
  )
}
