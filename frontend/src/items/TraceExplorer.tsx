import { useEffect } from 'react'
import { ArrowLeft } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { Item, Span } from '@/ingest/display'
import { useTraceKeys } from '@/trace/useTraceKeys'
import { useEvidence } from './useEvidence'
import { ExecutionDetails } from './ExecutionDetails'
import { itemLink, itemsPath } from '@/layout/navigation'
import { TraceNavigation } from '@/trace/TraceNavigation'
import { CodeBlock } from '@/trace/ToolDetails'
import { Transcript } from '@/trace/Transcript'
import { Outcome } from './Outcome'
import { SpanTree } from './SpanTree'
import type { ItemsState } from './useItems'

type Props = { item: Item; step?: Span; state: ItemsState }

export function TraceExplorer({ item, step, state: { filtered, select } }: Props) {
  const { trace } = item
  const queue = filtered.includes(item) ? filtered : [item]
  const position = queue.indexOf(item)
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
            <span className="text-secondary">Simulation · {item.role}</span>
          </div>
          <Transcript
            trace={trace}
            controls={calls}
            locate={locate}
            answer={
              item.conflict && (
                <div className="rounded-md border p-3 text-[13px]">
                  <h3 className="mb-1 text-warning">Conflicting answers · unresolved</h3>
                  <p>
                    {item.batches[0]} · {trace.answer}
                  </p>
                  <p>
                    {item.conflict.batch} · {item.conflict.answer}
                  </p>
                </div>
              )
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
          <ExecutionDetails item={item} />
          <SpanTree item={item} active={step} inspect={open} />
        </div>
      </div>
    </div>
  )
}
