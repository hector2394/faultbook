import { memo } from 'react'
import { Button } from '@/components/ui/button'
import { itemHref } from '@/local/itemRoutes'
import type { components } from '@/local/openapi'

type Props = {
  rows: components['schemas']['Prediction'][]
  run: number
  positions: ReadonlyMap<string, { index: number; revision: number }>
  project: string
  reveal: (run: number, execution: string) => void
  requested?: string
}

const resultsPerBlock = 32

export function Predictions({ rows, ...props }: Props) {
  if (rows.length <= resultsPerBlock) return <Block {...props} rows={rows} />
  const blocks = []
  for (let i = 0; i < rows.length; i += resultsPerBlock) {
    const group = rows.slice(i, i + resultsPerBlock)
    blocks.push(
      <div
        key={i}
        className="-mx-1 space-y-3 px-1 [content-visibility:auto]"
        style={{ containIntrinsicBlockSize: `auto ${group.length * 4}rem` }}
      >
        <Block
          {...props}
          rows={group}
          requested={group.find((p) => p.execution === props.requested)?.execution}
        />
      </div>,
    )
  }
  return blocks
}

function focusResult(result: HTMLParagraphElement | null) {
  result?.focus()
}

// Each status check returns every prediction, even when only one result changed.
function sameBlock(a: Props, b: Props) {
  return (
    a.project === b.project &&
    a.run === b.run &&
    a.reveal === b.reveal &&
    a.requested === b.requested &&
    a.positions === b.positions &&
    a.rows.length === b.rows.length &&
    a.rows.every((p, i) => {
      const q = b.rows[i]!
      return (
        p.execution === q.execution &&
        p.revision === q.revision &&
        p.done === q.done &&
        p.remaining === q.remaining &&
        p.stale === q.stale &&
        p.result?.status === q.result?.status &&
        p.result?.reason === q.result?.reason
      )
    })
  )
}

const Block = memo(function Block({
  rows,
  run,
  project,
  positions,
  reveal,
  requested: focused,
}: Props) {
  return rows.map((p) => {
    const item = positions.get(p.execution)
    const index = item?.index ?? -1
    const changed = item?.revision !== p.revision
    const requested = focused === p.execution
    return (
      <div key={p.execution} className="space-y-1 border-t pt-3 text-sm">
        <a className="text-link underline" href={itemHref(project, p.execution)}>
          {(changed ? 'Current trace #' : 'Trace #') + (index + 1)}
        </a>
        {` · Evidence v${p.revision}${p.stale ? ' · Stale' : ''}`}
        {p.result ? (
          <p ref={requested ? focusResult : undefined} tabIndex={requested ? -1 : undefined}>
            <strong>{p.result.status}</strong>
            {' · ' + p.result.reason}
          </p>
        ) : !p.done ? (
          <p>No result recorded yet.</p>
        ) : changed ? (
          <p>Evidence changed. Run a fresh revision.</p>
        ) : p.remaining ? (
          <p>
            {`Hidden · ${p.remaining} blind decision${p.remaining === 1 ? '' : 's'} left for this input. ` +
              'Finish Outcome and all failure modes.'}
          </p>
        ) : (
          <div>
            <Button variant="outline" size="sm" onClick={() => reveal(run, p.execution)}>
              Reveal result
            </Button>
          </div>
        )}
      </div>
    )
  })
}, sameBlock)
