import { useCallback, useState } from 'react'
import { Button } from '@/components/ui/button'
import { accessProblem, type LocalApi, type Verdicts } from './api'
import { itemHref } from './itemRoutes'
import { useLocalRead } from './useLocalRead'

type Props = { api: LocalApi; project: string }
type Batch = Verdicts['batches'][number]
type Report = NonNullable<Verdicts['report']>

export function ImportedVerdicts({ api, project }: Props) {
  const state = useLocalRead(useCallback(() => api.externalVerdicts({ kind: 'list' }), [api]))
  if (!state) return <p role="status">Loading imports…</p>
  if (state.kind !== 'ready')
    return (
      <p role="alert">{(state.kind === 'error' && state.message) || 'Could not load verdicts.'}</p>
    )
  return <Collection api={api} project={project} initial={state.value} />
}

function Collection({ api, project, initial }: Props & { initial: Verdicts }) {
  const [data, setData] = useState(initial)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function read(batch?: Batch, page = 1) {
    setBusy(true)
    setError('')
    setData((current) => ({ ...current, report: null }))
    try {
      setData(
        await api.externalVerdicts(
          batch ? { kind: 'reveal', batch: batch.id, token: batch.token, page } : { kind: 'list' },
        ),
      )
    } catch (reason) {
      setError(
        accessProblem(reason) ??
          'The batch or review may have changed. Refresh the list and finish the current review.',
      )
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="space-y-4 wrap-anywhere">
      <h1>Imported verdicts</h1>
      <p>
        These are frozen judgments from your files. Finish the outcome and each failure mode in{' '}
        <a className="text-link underline" href="#/review">
          Review
        </a>{' '}
        for every attempt of the same inputs. Deferred decisions stay open.
      </p>
      <p className="text-secondary">
        Revealing a batch records the original labels. Later edits count as informed by the verdict.
      </p>
      {error && <p role="alert">{error}</p>}
      <Button variant="outline" disabled={busy} onClick={() => void read()}>
        Refresh list
      </Button>
      {!data.batches.length && (
        <p>
          No development verdicts yet.{' '}
          <a className="text-link underline" href="#/import">
            Import JSONL
          </a>{' '}
          and expand External judge to map the grade.
        </p>
      )}
      {data.batches.map((batch) => (
        <section key={batch.id} className="border-t py-4 space-y-3">
          <h2>
            {batch.filename || 'Development batch'} · {batch.source} · {batch.id.slice(0, 8)}
          </h2>
          <p>
            {batch.total} {batch.total === 1 ? 'execution' : 'executions'} ·{' '}
            {batch.remaining ? batch.remaining + ' review decisions left' : 'Review complete'}
          </p>
          {data.report?.batch === batch.id && !busy ? (
            <VerdictReport
              report={data.report}
              project={project}
              open={(page) => void read(batch, page)}
            />
          ) : (
            <Button disabled={busy || !!batch.remaining} onClick={() => void read(batch)}>
              Reveal verdicts
            </Button>
          )}
        </section>
      ))}
    </div>
  )
}

function VerdictReport({
  report,
  project,
  open,
}: {
  report: Report
  project: string
  open: (page: number) => void
}) {
  return (
    <div className="space-y-4">
      <p>
        Counts describe these executions. Repeated inputs can appear more than once. Changed or
        informed reviews stay out of the totals.
      </p>
      <div className="space-y-3">
        {report.summaries.map((summary) => (
          <div key={JSON.stringify(summary.version)} className="bg-muted p-3 rounded-md">
            <h3>Grader · {summary.version ?? 'Version unknown'}</h3>
            <p>
              {summary.graded} graded · {summary.ungraded} ungraded · {summary.errors}{' '}
              {summary.errors === 1 ? 'error' : 'errors'} · {summary.stale} excluded
            </p>
            <p>
              Misses ·{' '}
              {summary.failures ? summary.misses + ' of ' + summary.failures : 'No graded failures'}
            </p>
            <p>
              False alarms ·{' '}
              {summary.passes ? summary.false_alarms + ' of ' + summary.passes : 'No graded passes'}
            </p>
          </div>
        ))}
      </div>
      <table className="w-full table-fixed text-left">
        <thead>
          <tr className="border-b">
            <th scope="col" className="p-2">
              Execution
            </th>
            <th scope="col" className="p-2">
              Original review
            </th>
            <th scope="col" className="p-2">
              External verdict
            </th>
          </tr>
        </thead>
        <tbody>
          {report.rows.map((row) => (
            <tr key={row.key} className="border-b align-top">
              <td className="p-2">
                <a className="text-link underline" href={itemHref(project, row.key)}>
                  {row.execution}
                </a>
              </td>
              <td className="p-2">
                {row.human}
                {row.stale && <p className="text-warning">Excluded</p>}
              </td>
              <td className="p-2">
                {row.verdict}
                <p className="text-secondary">{row.version ?? 'Version unknown'}</p>
                {row.error && (
                  <details>
                    <summary className="cursor-pointer">Grader error</summary>
                    <p>{row.error}</p>
                  </details>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {(report.more || report.page > 1) && (
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            disabled={report.page === 1}
            onClick={() => open(report.page - 1)}
          >
            Previous
          </Button>
          <Button variant="outline" disabled={!report.more} onClick={() => open(report.page + 1)}>
            Next
          </Button>
        </div>
      )}
    </div>
  )
}
