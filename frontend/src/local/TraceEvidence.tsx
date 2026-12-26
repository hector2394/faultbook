import { ChevronRight } from 'lucide-react'
import { cn, spanTitle } from '@/components/utils'
import type { Execution } from './api'
import { LongText } from './evidence/LongText'

type Trace = NonNullable<Execution['trace']>
type Span = Trace['spans'][number]

function elapsed(ns: string | null) {
  if (ns === null) return 'Unknown'
  // Keep the nanoseconds exact even beyond the safe integer range.
  const scale = Math.min(3, Math.floor((ns.length - 1) / 3))
  if (!scale) return ns + ' ns'
  const point = ns.length - scale * 3
  const fraction = ns.slice(point).replace(/0+$/, '')
  return ns.slice(0, point) + (fraction && '.' + fraction) + ' ' + ['ns', 'µs', 'ms', 's'][scale]
}

function SpanFields({ span }: { span: Span }) {
  const values = Object.entries(span.fields)
  const title = spanTitle(span.name)
  return (
    <details
      data-span={span.id}
      className="group rounded-md border bg-background [contain:style] open:border-emphasis"
    >
      <summary className="flex flex-wrap items-center gap-2 rounded-md p-3 font-medium hover:bg-hover">
        <ChevronRight
          className="size-4 shrink-0 text-secondary group-open:rotate-90"
          aria-hidden="true"
        />
        <span
          className={cn(
            'line-clamp-3 min-w-0 flex-1 basis-32 [overflow-wrap:anywhere]',
            title === span.name && 'group-open:line-clamp-none',
          )}
        >
          {title ?? (span.operation === 'log' ? 'Unlinked log' : 'Unnamed span')}
        </span>
        <span className="badge bg-muted text-secondary">{span.operation}</span>
        {span.conflicts.length > 0 && <span className="text-warning">Conflicting evidence</span>}
        {span.operation === 'tool' && span.tool_flags.includes('failed') && (
          <span className="text-danger">Tool failure</span>
        )}
        {span.operation === 'tool' && span.tool_flags.includes('missing') && (
          <span className="text-warning">Missing tool result</span>
        )}
      </summary>
      <dl className="space-y-3 border-t p-3 text-[13px] lg:[contain-intrinsic-block-size:16rem] lg:group-open:[content-visibility:auto]">
        {span.name && title !== span.name && (
          <div>
            <dt className="font-medium">Full span name</dt>
            <dd>
              <LongText text={span.name} />
            </dd>
          </div>
        )}
        {span.id !== null && (
          <div>
            <dt className="text-secondary">
              {span.operation === 'log' ? 'Related span ID' : 'Span ID'}
            </dt>
            <dd className="font-mono [overflow-wrap:anywhere]">{span.id}</dd>
          </div>
        )}
        {values.map(([field, value]) => (
          <div key={field}>
            <dt className="font-medium [overflow-wrap:anywhere]">{field}</dt>
            <dd>
              <LongText text={value} />
            </dd>
          </div>
        ))}
        {span.conflicts.map((field) => (
          <div key={'conflict:' + field} className="border-l-2 pl-3">
            <dt className="font-medium text-warning [overflow-wrap:anywhere]">Conflict: {field}</dt>
            <dd>
              {(span.conflict_values[field] ?? []).length > 0 ? (
                <ul className="space-y-2">
                  {span.conflict_values[field]?.map((value, index) => (
                    <li key={index}>
                      <span className="badge capitalize">{value.kind}</span>
                      <LongText text={value.text} />
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-secondary">
                  Conflicting values are not available in this summary.
                </p>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </details>
  )
}

export function TraceEvidence({ trace }: { trace: Trace }) {
  return (
    <section
      aria-label="Trace evidence"
      className="space-y-2 rounded-lg border bg-panel p-3 sm:p-4"
    >
      <h2>Trace evidence</h2>
      <dl className="grid grid-cols-3 gap-2 py-2 text-xs [overflow-wrap:anywhere] sm:text-[13px]">
        <div>
          <dt className="text-secondary">Model calls</dt>
          <dd className="font-mono">{trace.model_calls}</dd>
        </div>
        <div>
          <dt className="text-secondary">Elapsed time</dt>
          <dd className="font-mono" title={trace.elapsed_ns ? trace.elapsed_ns + ' ns' : undefined}>
            {elapsed(trace.elapsed_ns)}
          </dd>
        </div>
        <div>
          <dt className="text-secondary">Unlinked logs</dt>
          <dd className="font-mono">{trace.unlinked_logs}</dd>
        </div>
      </dl>
      {trace.truncated && (
        <p className="text-warning" role="status">
          Some saved evidence is missing from this view.
        </p>
      )}
      {trace.spans.map((span, index) => (
        <SpanFields key={`${span.id ?? 'anonymous'}-${index}`} span={span} />
      ))}
      {!trace.spans.length && <p className="text-secondary">No linked spans to show.</p>}
      {trace.unlinked_log_evidence.length > 0 && (
        <div className="space-y-2">
          <h3>Unlinked log evidence</h3>
          {trace.unlinked_log_evidence.map((entry, index) => (
            <SpanFields key={`${entry.id ?? 'anonymous'}-${index}`} span={entry} />
          ))}
        </div>
      )}
    </section>
  )
}
