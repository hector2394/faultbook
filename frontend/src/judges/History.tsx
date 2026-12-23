import { Button } from '@/components/ui/button'
import { itemHref } from '@/local/itemRoutes'
import type { components } from '@/local/openapi'
import type { State } from '@/review/local/session'

type Types = components['schemas']

export function Changes({
  before,
  after,
}: {
  before: Types['Snapshot']
  after: Types['Snapshot']
}) {
  const flatten = (s: Types['Snapshot']) => ({
    ...s.criteria,
    ...s.settings,
    check_version: s.check_version,
    approvals: s.approvals?.map((token) => token.slice(0, 8)),
    decision: s.criteria.rule,
  })
  const a = flatten(before)
  const b = flatten(after)
  return (
    <div className="space-y-2 text-sm">
      {(Object.keys(b) as (keyof typeof b)[])
        .filter((key) => JSON.stringify(a[key]) !== JSON.stringify(b[key]))
        .map((key) => (
          <div key={key}>
            <strong>{key === 'rule' ? 'check' : key}</strong>
            <del className="block text-secondary">{JSON.stringify(a[key])}</del>
            <ins className="block">{JSON.stringify(b[key])}</ins>
          </div>
        ))}
    </div>
  )
}

export function History({
  data,
  state,
  project,
  reveal,
  disabled,
}: {
  data: Types['JudgeState']
  state: State
  project: string
  reveal: (run: number, id: string) => void
  disabled: boolean
}) {
  return (
    <section className="space-y-4">
      <h2>Revision history</h2>
      {!data.candidates.length && <p>No saved judges for this mode.</p>}
      {data.candidates
        .map((candidate, index) => {
          const previous = data.candidates[index - 1]
          return (
            <details key={candidate.id} className="space-y-3 rounded-lg border p-4">
              <summary className="cursor-pointer">
                #{candidate.id} · {candidate.frozen ? 'Frozen' : 'Draft'}
                {candidate.stale ? ' · Stale' : ''} · {candidate.reason}
              </summary>
              {previous && <Changes before={previous.snapshot} after={candidate.snapshot} />}
              <pre className="whitespace-pre-wrap text-xs">
                {JSON.stringify(candidate.snapshot, null, 2)}
              </pre>
            </details>
          )
        })
        .reverse()}
      {data.runs.length > 0 && <h2>Development results</h2>}
      {data.runs.map((run) => {
        const visible = run.predictions.filter((p) => p.result)
        const judge = data.candidates.find((candidate) => candidate.id === run.candidate)
        // Only the latest judge can be run again.
        const continues =
          judge?.snapshot.settings.rule.check === 'model' &&
          !judge.stale &&
          judge === data.candidates.at(-1)
        const count = (status: string) => visible.filter((p) => p.result?.status === status).length
        return (
          <article className="space-y-3 rounded-lg border p-4" key={run.id}>
            <h3 className="font-medium">
              Run {run.id} · Judge #{run.candidate} · {run.status} · {run.completed}/{run.total}
            </h3>
            {run.problem && (
              <p className="text-warning">
                {run.problem} Finished results are saved.
                {continues && ' See the cost again to continue with the rest.'}
              </p>
            )}
            <p className="text-sm text-secondary">
              Revealed · {count('Pass')} passed · {count('Fail')} failed ·{' '}
              {count('Missing evidence')} missing · {count('Check error')} errors
            </p>
            <p className="text-sm">
              Unsuccessful checks · {count('Missing evidence') + count('Check error')}
            </p>
            {run.predictions.length < run.total && <p>Some traces are no longer available.</p>}
            {run.predictions.map((p) => {
              const index = state.items.findIndex((t) => t.id === p.execution)
              const changed = state.items[index]?.revision !== p.revision
              return (
                <div key={p.execution} className="space-y-1 border-t pt-3 text-sm">
                  <a className="text-link underline" href={itemHref(project, p.execution)}>
                    {changed ? 'Current trace' : 'Trace'} #{index + 1}
                  </a>{' '}
                  · Evidence v{p.revision}
                  {p.stale ? ' · Stale' : ''}
                  {p.result ? (
                    <p>
                      <strong>{p.result.status}</strong> · {p.result.reason}
                    </p>
                  ) : !p.done ? (
                    <p>No result recorded yet.</p>
                  ) : changed ? (
                    <p>Evidence changed. Run a fresh revision.</p>
                  ) : p.remaining ? (
                    <p>
                      Hidden · {p.remaining} blind decisions left for this input. Finish Outcome and
                      all failure modes.
                    </p>
                  ) : (
                    <div>
                      <Button
                        variant="outline"
                        size="sm"
                        disabled={disabled}
                        onClick={() => reveal(run.id, p.execution)}
                      >
                        Reveal result
                      </Button>
                    </div>
                  )}
                </div>
              )
            })}
          </article>
        )
      })}
    </section>
  )
}
