import { BlindReport } from '@/judges/blind/BlindReport'
import type { DemoApi } from './api'
import { ReadError } from './ReadError'
import { useLocalRead } from './useLocalRead'

export function DemoReport({ api }: { api: DemoApi }) {
  const result = useLocalRead(api.getReport)
  if (!result) return <p role="status">Loading the judge report…</p>
  if (result.kind !== 'ready' || !result.value.report)
    return (
      <ReadError {...result} heading="Judge report">
        Could not load the judge report.
      </ReadError>
    )
  const test = result.value
  const { criteria } = test.judge.snapshot
  return (
    <div className="space-y-4">
      <h1>Judge report</h1>
      <p>
        A fictional judge flags answers with this failure: {criteria.definition} It was frozen, then
        compared with human labels on {test.total} inputs it had not been tuned on.
      </p>
      <BlindReport test={{ ...test, report: result.value.report }} />
    </div>
  )
}
