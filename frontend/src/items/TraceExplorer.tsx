import { useEffect } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { Evidence, Item, Span } from '@/ingest/display'
import { useTraceKeys } from '@/trace/useTraceKeys'
import { useEvidence } from './useEvidence'
import { ExecutionDetails } from './ExecutionDetails'
import { itemLink, itemsPath } from '@/layout/navigation'
import { TraceNavigation } from '@/trace/TraceNavigation'
import { CodeBlock } from '@/trace/ToolDetails'
import { Transcript } from '@/trace/Transcript'
import { MappingComparison } from './MappingComparison'
import { ConflictDecision } from './ConflictDecision'
import { inputSummary, selectedVersion } from './inputs'
import { Outcome } from './Outcome'
import { SpanTree } from './SpanTree'
import type { ItemsState } from './useItems'

type Props = { item: Item; evidence?: Evidence; step?: Span; state: ItemsState }

function ConflictingAnswers({ item, resolve }: { item: Item; resolve: ItemsState['resolve'] }) {
  const { conflict } = item
  if (!conflict) return null
  return (
    <div className="space-y-2 rounded-md border p-3 text-[13px]">
      {item.resolution ? (
        <h3 className="text-success">Conflicting answers · resolved</h3>
      ) : (
        <h3 className="text-warning">Conflicting answers · unresolved</h3>
      )}
      {[...item.batches].sort().map((batch) => (
        <div key={batch} className="flex flex-wrap items-center gap-2">
          <p>
            {batch} · {conflict.batches.includes(batch) ? conflict.answer : item.trace.answer}
          </p>
          {item.resolution?.choice === batch && <span className="badge good">Selected</span>}
        </div>
      ))}
      <ConflictDecision item={item} resolve={resolve} />
    </div>
  )
}

export function TraceExplorer({
  item: execution,
  evidence,
  step,
  state: { filtered, select, resolve, groups },
}: Props) {
  const item = evidence ? { ...execution, ...evidence } : execution
  const { trace } = item
  const chosen = selectedVersion(execution)
  const queue = filtered.includes(execution) ? filtered : [execution]
  const position = queue.indexOf(execution)
  const { calls, open, locate } = useEvidence(item, step)

  function move(position: number) {
    const next = queue[position]
    if (!next) return false
    window.location.hash = itemLink(next.trace.id)
    return true
  }

  useEffect(() => select(trace.id), [trace.id, select])
  useTraceKeys(position, move, calls.toggleAll)

  return (
    <div className="review-frame [overflow-wrap:anywhere]">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-3 lg:px-7">
        <Button asChild size="sm" variant="ghost">
          <a href={itemsPath}>
            <ArrowLeft />
            Back to items
          </a>
        </Button>
        <TraceNavigation id={trace.id} total={queue.length} position={position} onMove={move} />
      </div>
      {!evidence ? (
        <MappingComparison item={execution} resolve={resolve} />
      ) : (
        <>
          {item.revisions && (
            <div className="flex flex-wrap items-center gap-3 border-b bg-muted px-5 py-2 text-[13px] lg:px-7">
              <span className="font-medium">
                Mapping v{item.projection?.version} ·{' '}
                {chosen ? (chosen === evidence ? 'selected' : 'other version') : 'unresolved'}
              </span>
              <a className="font-medium text-link hover:underline" href={itemLink(trace.id)}>
                Compare mappings
              </a>
            </div>
          )}
          <p className="border-b bg-muted px-5 py-2 text-xs lg:hidden">
            Use a desktop for side-by-side inspection.{' '}
            <a
              href="#span-tree"
              className="text-link underline"
              onClick={(event) => {
                event.preventDefault()
                document.getElementById('span-tree')?.focus()
              }}
            >
              Jump to spans
            </a>
          </p>
          <div className="review-grid">
            <div
              className="min-w-0 space-y-5 overflow-y-auto p-5 lg:px-8"
              tabIndex={0}
              role="region"
              aria-label="Scroll transcript"
            >
              <div className="flex flex-wrap items-center gap-2 text-[13px]">
                <span className="font-medium">Execution</span> <Outcome item={item} />
                <span className="text-secondary">Simulation</span>
              </div>
              <Transcript
                trace={trace}
                controls={calls}
                locate={locate}
                answer={item.conflict && <ConflictingAnswers item={item} resolve={resolve} />}
              />
              {item.error && <CodeBlock title="Execution error" text={item.error} />}
              {item.reference && (
                <div>
                  <h2>Reference</h2>
                  <p className="mt-2">{item.reference}</p>
                </div>
              )}
            </div>
            <div
              className="min-w-0 space-y-5 overflow-y-auto border-t bg-panel p-5 lg:border-l lg:border-t-0 lg:p-6"
              id="span-tree"
              tabIndex={0}
              role="region"
              aria-label="Execution details"
            >
              <ExecutionDetails
                item={item}
                group={
                  inputSummary(execution).group === item.inputGroupId
                    ? groups.get(item.inputGroupId)
                    : undefined
                }
              />
              <SpanTree item={item} active={step} inspect={open} />
            </div>
          </div>
        </>
      )}
    </div>
  )
}
