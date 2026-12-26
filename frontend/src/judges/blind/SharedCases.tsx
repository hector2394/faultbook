import type { components } from '@/local/openapi'

type Props = {
  first: number
  second: number
  shared: components['schemas']['SharedReport']
}

export function SharedCases({ first, second, shared }: Props) {
  const { coverage, deferred, misses, false_alarms: alarms } = shared
  const rows = [
    ['Scored', coverage],
    ['Reviewer deferred', deferred],
    ['Misses', misses],
    ['False alarms', alarms],
  ] as const
  return (
    <section className="space-y-2">
      <h3>Shared cases</h3>
      <p>
        Both judges scored {coverage.both} of {coverage.total} inputs. A missing result or check
        error leaves that input unscored by the affected judge.
      </p>
      <div className="overflow-x-auto" role="region" aria-label="Judge comparison" tabIndex={0}>
        <table
          className="w-full text-right tabular-nums text-xs sm:text-sm [overflow-wrap:normal]"
          aria-label="Shared cases"
        >
          <thead className="border-b bg-muted">
            <tr>
              <th scope="col" className="p-2 max-sm:px-1 text-left">
                Count
              </th>
              {['Both', 'Only #' + first, 'Only #' + second, 'Neither', 'Inputs'].map((title) => (
                <th scope="col" className="p-2 max-sm:px-1" key={title}>
                  {title}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, row]) => (
              <tr key={name} className="border-b">
                <th scope="row" className="p-2 max-sm:px-1 text-left font-medium">
                  {name}
                </th>
                {(['both', 'first_only', 'second_only', 'neither', 'total'] as const).map((key) => (
                  <td className="p-2 max-sm:px-1" key={key}>
                    {row.total || key === 'total' ? row[key] : '—'}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!coverage.both || (!misses.total && !alarms.total) ? (
        <p className="text-warning">
          Comparison unavailable. No input has two usable verdicts and a definite human label.
        </p>
      ) : (
        <>
          <p>
            Misses count failures a judge passed. False alarms count passes it flagged. These rows
            cover only inputs with two verdicts and a definite human label. In each row, Neither
            counts the inputs both judges got right.
          </p>
          {(!misses.total || !alarms.total) && (
            <p className="text-warning">
              No shared {misses.total ? 'passes' : 'failures'}. The{' '}
              {misses.total ? 'false alarm' : 'miss'} rate is unknown.
            </p>
          )}
        </>
      )}
      <p className="text-secondary">
        The shared cases can leave out harder inputs. Use each judge’s full report below to assess
        your limits.
      </p>
    </section>
  )
}
