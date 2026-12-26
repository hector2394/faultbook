import { useCallback, useState } from 'react'
import type { Compare, LocalApi, Pair } from '../api'
import { itemHref } from '../itemRoutes'
import { fieldStyle } from '../MappingFields'
import { useLocalRead } from '../useLocalRead'

type Props = {
  api: LocalApi
  project: string
  row: Pair
  change: string
  spec: Compare
  choose: (side: 'before' | 'after', attempts: Pair['before'], key: string) => void
}

export function PairRow({ api, project, row, change, spec, choose }: Props) {
  const [open, setOpen] = useState(false)
  const left = row.before.find((a) => a.selected)
  const right = row.after.find((a) => a.selected)
  const tone =
    row.change === 'regressed'
      ? 'text-danger'
      : row.change === 'recovered'
        ? 'text-success'
        : 'text-secondary'
  return (
    <article className="space-y-2 py-4 wrap-anywhere">
      <h3 className="flex flex-wrap justify-between gap-2">
        <span>
          Input <code>{row.input_id ?? 'ID unavailable'}</code>
        </span>
        <span className={tone}>{change}</span>
      </h3>
      <div className="grid gap-3 sm:grid-cols-2">
        {(['before', 'after'] as const).map((side) => {
          const attempts = row[side]
          const selected = attempts.find((a) => a.selected)
          const label = side === 'before' ? 'Before' : 'After'
          return (
            <div key={side} className="min-w-0 space-y-1">
              <div className="text-secondary">{label}</div>
              {attempts.length === 0 && <p>No counterpart</p>}
              {attempts.length > 1 && (
                <select
                  className={fieldStyle}
                  aria-label={label + ' attempt for ' + row.input_id}
                  value={selected?.key ?? ''}
                  onChange={(event) => choose(side, attempts, event.target.value)}
                >
                  <option value="">Choose from {attempts.length} attempts</option>
                  {attempts.map((a) => (
                    <option key={a.key} value={a.key}>
                      {a.execution ?? 'No ID'} · {a.state}
                    </option>
                  ))}
                </select>
              )}
              {selected && (
                <p>
                  <a className="text-link underline" href={itemHref(project, selected.key)}>
                    {selected.execution ?? 'Open execution'}
                  </a>{' '}
                  · {selected.state} · {selected.review ?? 'Unreviewed'}
                </p>
              )}
            </div>
          )
        })}
      </div>
      {left && right && left.key !== right.key && row.change !== 'unresolved' && (
        <details onToggle={(event) => setOpen(event.currentTarget.open)}>
          <summary className="cursor-pointer text-link">Compare recorded evidence</summary>
          {open && <FirstDifference api={api} spec={spec} left={left.key} right={right.key} />}
        </details>
      )}
    </article>
  )
}

function FirstDifference({
  api,
  spec,
  left,
  right,
}: Pick<Props, 'api' | 'spec'> & { left: string; right: string }) {
  const { before, after } = spec
  const result = useLocalRead(
    useCallback(
      () => api.inspect({ before, after, left, right }),
      [api, before, after, left, right],
    ),
  )
  if (!result) return <p role="status">Checking evidence…</p>
  if (result.kind !== 'ready')
    return (
      <p role="alert">
        {(result.kind === 'error' && result.message) ||
          'Could not compare these attempts. Reload the batches.'}
      </p>
    )
  const diff = result.value
  if (diff.kind === 'unavailable')
    return <p>No comparable ordered evidence. Open each execution to check the source.</p>
  if (diff.kind === 'unchanged') return <p>No change in the recorded sequence.</p>
  return (
    <div className="mt-2 space-y-2 bg-muted p-3 rounded-md">
      <p>
        First changed {diff.kind === 'tool' ? 'tool result' : 'evidence entry'} at position{' '}
        {diff.position}
      </p>
      <div className="grid gap-3 sm:grid-cols-2">
        {(['before', 'after'] as const).map((side) => (
          <div key={side} className="min-w-0">
            <p className="text-secondary">{side === 'before' ? 'Before' : 'After'}</p>
            <pre className="whitespace-pre-wrap wrap-anywhere text-sm">
              {diff[side] ?? 'No entry'}
            </pre>
          </div>
        ))}
      </div>
    </div>
  )
}
