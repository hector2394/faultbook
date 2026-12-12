import { Check, CircleAlert } from 'lucide-react'
import type { Summary, Validation } from './display'
import { inputConflictSignal, inputReviews } from './inputReview'

function Counts({ summary }: { summary: Summary }) {
  return (
    <dl className="panel grid grid-cols-2 gap-4 bg-panel p-5 sm:grid-cols-4">
      {Object.entries(summary).map(([outcome, count]) => (
        <div key={outcome}>
          <dt className="text-[13px] capitalize text-secondary">{outcome}</dt>
          <dd className="mt-1 font-mono text-xl font-medium">{count}</dd>
        </div>
      ))}
    </dl>
  )
}

export function ImportStatus({
  result,
  complete,
}: {
  result?: Exclude<Validation, { kind: 'matches' }>
  complete?: boolean
}) {
  if (!result)
    return (
      <div className="space-y-3" role="status">
        <progress aria-label="Full-file validation" className="w-full" />
        <p>Checking the entire example. Items will stay unchanged until you confirm.</p>
      </div>
    )
  if (result.kind === 'failed')
    return (
      <div role="alert" className="space-y-3">
        <h2 className="flex items-center gap-2 text-danger">
          <CircleAlert className="size-5" />
          No items changed
        </h2>
        <p>{result.message}</p>
      </div>
    )
  const pending = result.kind === 'ready' ? inputReviews(result.workspace.items).size : 0
  return (
    <div className="space-y-4">
      <h2 className="flex items-center gap-2">
        <Check className="size-5 text-success" />
        {complete ? 'Simulation complete' : 'Full file checked'}
      </h2>
      <Counts summary={result.summary} />
      {pending > 0 && (
        <div
          role="status"
          className="flex items-start gap-3 rounded-md border bg-panel p-4 text-[13px]"
        >
          <CircleAlert className="size-5 shrink-0 text-warning" />
          <div className="space-y-1">
            <p className="font-medium text-warning">{pending} executions need input ID review</p>
            <p>
              This count includes earlier runs in Items. Different inputs share an ID, so these runs
              stay outside input groups. Filter by <strong>{inputConflictSignal}</strong> to compare
              them.
            </p>
          </div>
        </div>
      )}
      {result.summary.conflicting > 0 && (
        <p className="text-warning">
          Both versions are kept for inspection. Conflicts remain unresolved. Filter Items by
          Conflict to compare them.
        </p>
      )}
      <p>
        {result.kind === 'aggregate'
          ? 'Reserved batches show counts only. The Items list stays unchanged.'
          : complete
            ? 'Open Items to inspect the executions. Practice and study results are unchanged.'
            : 'Confirm to update Items in this tab.'}
      </p>
    </div>
  )
}
