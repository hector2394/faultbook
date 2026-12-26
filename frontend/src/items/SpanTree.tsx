import { memo } from 'react'
import { Boxes, CornerDownRight, FileCode2 } from 'lucide-react'
import { cn } from '@/components/utils'
import type { Item, Span } from '@/ingest/display'
import { evidenceLink } from '@/layout/navigation'
import { resultLabel } from '@/trace/ToolDetails'

type Props = {
  item: Item
  active?: Span
  inspect: (step: Span) => void
}

export const SpanTree = memo(function SpanTree({ item, active, inspect }: Props) {
  const children = new Map<string | undefined, Span[]>()
  const calls = new Map(
    item.trace.calls.map((call, index) => [call.id, { index, label: resultLabel(call.result) }]),
  )
  for (const span of item.spans) {
    const siblings = children.get(span.parentId) ?? []
    siblings.push(span)
    children.set(span.parentId, siblings)
  }
  function branch(parent?: string) {
    const spans = children.get(parent)
    if (!spans) return null
    return (
      <ul className={cn('space-y-1', parent && 'ml-3 border-l pl-2')}>
        {spans.map((span) => {
          const call = span.callId ? calls.get(span.callId) : undefined
          const Icon = call ? CornerDownRight : FileCode2
          return (
            <li key={span.id}>
              <a
                id={'step-' + span.id}
                href={evidenceLink(item, span.id)}
                aria-current={span.id === active?.id ? 'true' : undefined}
                className="flex scroll-m-4 items-start gap-2 rounded-md p-2 text-[13px] hover:bg-hover aria-current:bg-accent aria-current:text-link"
                onClick={(event) => {
                  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                  event.preventDefault()
                  inspect(span)
                }}
              >
                <Icon className="mt-0.5 size-4 shrink-0 text-secondary" />
                <span className="min-w-0">
                  <span className="block font-mono text-xs font-medium">
                    {call && String(call.index + 1).padStart(2, '0') + ' '}
                    {span.name}
                  </span>
                  <span className="text-xs text-secondary">
                    {call && call.label + ' · '}
                    {span.detail}
                  </span>
                </span>
              </a>
              {branch(span.id)}
            </li>
          )
        })}
      </ul>
    )
  }
  return (
    <section aria-label="Span tree" className="space-y-3">
      <h2 className="flex items-center gap-2">
        <Boxes className="size-4" /> Span tree{' '}
        <span className="font-mono text-sm text-secondary">{item.spans.length}</span>
      </h2>
      {calls.size > 0 && (
        <p className="text-xs text-secondary">Choose a tool span to inspect its evidence.</p>
      )}
      {branch() ?? <p>No spans recorded.</p>}
      {active && (
        <dl className="space-y-1 border-t pt-3 font-mono text-xs">
          <div>
            <dt className="inline text-secondary">Step </dt>
            <dd className="inline">{active.id}</dd>
          </div>
          <div>
            <dt className="inline text-secondary">Parent </dt>
            <dd className="inline">{active.parentId ?? 'Root'}</dd>
          </div>
        </dl>
      )}
    </section>
  )
})
