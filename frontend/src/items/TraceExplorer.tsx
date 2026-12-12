import { useEffect } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { selectedVersion, type Evidence, type Item, type Span } from '@/ingest/display'
import { inputSummary } from '@/ingest/inputReview'
import { useTraceKeys } from '@/trace/useTraceKeys'
import { useEvidence } from './useEvidence'
import { ExecutionDetails } from './ExecutionDetails'
import { itemLink, itemsPath } from '@/layout/navigation'
import { TraceNavigation } from '@/trace/TraceNavigation'
import { CodeBlock } from '@/trace/ToolDetails'
import { Transcript } from '@/trace/Transcript'
import { MappingComparison } from './MappingComparison'
import { BatchComparison } from './BatchComparison'
import { Outcome } from './Outcome'
import { SpanTree } from './SpanTree'
import type { ItemsState } from './useItems'

type Props = { item: Item; evidence?: Evidence; step?: Span; state: ItemsState }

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
          {(item.revisions || evidence.batch) && (
            <div className="flex flex-wrap items-center gap-3 border-b bg-muted px-5 py-2 text-[13px] lg:px-7">
              <span className="font-medium">
                {evidence.batch
                  ? 'OTLP · ' + evidence.batch
                  : 'Mapping v' + item.projection?.version}{' '}
                · {chosen ? (chosen === evidence ? 'selected' : 'other version') : 'unresolved'}
              </span>
              <a className="font-medium text-link hover:underline" href={itemLink(trace.id)}>
                {evidence.batch ? 'Compare answers' : 'Compare mappings'}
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
                answer={
                  item.conflict && !evidence.batch ? (
                    <BatchComparison item={execution} resolve={resolve} />
                  ) : undefined
                }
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
                    ? groups.forItem(execution)
                    : undefined
                }
                review={groups.reviews.get(execution.trace.id)}
              />
              <SpanTree item={item} active={step} inspect={open} />
            </div>
          </div>
        </>
      )}
    </div>
  )
}
