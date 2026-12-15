import { ChevronRight } from 'lucide-react'
import type { Execution } from './api'

type Trace = NonNullable<Execution['trace']>
type Span = Trace['spans'][number]

function TraceValue({ value }: { value: string }) {
  return (
    <pre className="font-mono whitespace-pre-wrap [overflow-wrap:anywhere]">
      {value === '' ? 'Empty text' : value}
    </pre>
  )
}

function SpanFields({ span }: { span: Span }) {
  const values = Object.entries(span.fields)
  return (
    <details data-span={span.id} className="group rounded-md border bg-background p-3">
      <summary className="flex flex-wrap items-center gap-2 font-medium">
        <ChevronRight className="size-4 group-open:rotate-90" aria-hidden="true" />
        <span>{span.name ?? (span.operation === 'log' ? 'Unlinked log' : 'Unnamed span')}</span>
        <span className="badge">{span.operation}</span>
        {span.conflicts.length > 0 && <span className="text-warning">Conflicting evidence</span>}
        {span.operation === 'tool' && span.tool_flags.includes('failed') && (
          <span className="text-danger">Tool failure</span>
        )}
        {span.operation === 'tool' && span.tool_flags.includes('missing') && (
          <span className="text-warning">Missing tool result</span>
        )}
      </summary>
      <dl className="mt-3 space-y-3">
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
              <TraceValue value={value} />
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
                      <TraceValue value={value.text} />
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
    <section aria-label="Trace evidence" className="space-y-4 rounded-lg border bg-panel p-4">
      <h2>Trace evidence</h2>
      <dl className="grid gap-3 sm:grid-cols-3">
        <div>
          <dt className="text-secondary">Model calls</dt>
          <dd className="font-mono">{trace.model_calls}</dd>
        </div>
        <div>
          <dt className="text-secondary">Elapsed time (ns)</dt>
          <dd className="font-mono">{trace.elapsed_ns ?? 'Unknown'}</dd>
        </div>
        <div>
          <dt className="text-secondary">Unlinked logs</dt>
          <dd className="font-mono">{trace.unlinked_logs}</dd>
        </div>
      </dl>
      {trace.truncated && (
        <p className="text-warning" role="status">
          This bounded view omits some saved trace evidence.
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
