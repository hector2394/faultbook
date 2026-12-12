import { ArrowRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { evidenceVersions, selectedVersion, type Item } from '@/ingest/display'
import { itemLink } from '@/layout/navigation'
import { CodeBlock } from '@/trace/ToolDetails'
import { ConflictDecision } from './ConflictDecision'
import { InputWarning } from './ExecutionDetails'
import type { ItemsState } from './useItems'

export function MappingComparison({
  item,
  resolve,
  review,
}: {
  item: Item
  resolve: ItemsState['resolve']
  review?: Item[]
}) {
  const selected = selectedVersion(item)
  return (
    <section
      className="page w-full space-y-5 overflow-y-auto"
      role="region"
      aria-label="Mapping comparison"
      tabIndex={0}
    >
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="text-xl">Compare mappings</h2>
        {selected ? (
          <span className="badge good">Resolved</span>
        ) : (
          <span className="badge warn">Unresolved</span>
        )}
      </div>
      <p className="text-body">
        These mappings describe the same execution. Compare the inputs and tool calls before
        choosing which evidence to use.
      </p>
      {review && <InputWarning item={item} review={review} />}
      <ConflictDecision item={item} resolve={resolve} />
      <div className="grid gap-4 md:grid-cols-2">
        {evidenceVersions(item).map(({ projection, trace, reference, error, metadata }) => {
          if (!projection) return null
          const { batch, version } = projection
          return (
            <article
              key={version}
              className="panel flex min-w-0 flex-col gap-4 bg-panel p-4 sm:p-5"
            >
              <h3 className="font-mono text-sm">
                <span>
                  {batch} · v{version}
                </span>
                {selected?.projection?.version === version && (
                  <span className="badge good ml-2 font-sans">Selected</span>
                )}
              </h3>
              <dl className="flex-1 space-y-3 border-t pt-3 text-[13px]">
                {Object.entries({
                  'Input ID': trace.inputId,
                  Input: trace.question,
                  [error ? 'Execution error' : 'Actual response']:
                    error ?? trace.answer ?? 'Missing',
                  Reference: reference,
                  Metadata: metadata,
                  'Tool calls': trace.calls.length,
                }).map(([field, value]) => (
                  <div key={field} className="grid gap-1 sm:grid-cols-[7rem_1fr]">
                    <dt className="text-secondary">{field}</dt>
                    <dd className="min-w-0 whitespace-pre-line">{value ?? 'Unmapped'}</dd>
                  </div>
                ))}
              </dl>
              <Button asChild size="sm" variant="outline" className="self-start">
                <a href={itemLink(item.trace.id, undefined, version)}>
                  Inspect version {version} <ArrowRight />
                </a>
              </Button>
            </article>
          )
        })}
      </div>
      {item.revisions?.map(({ batch, version, values }) => (
        <details key={version} className="panel bg-panel text-[13px]">
          <summary className="cursor-pointer rounded-lg p-4 font-medium">
            Previous values · {batch} · v{version}
          </summary>
          <div className="space-y-3 px-4 pb-4">
            {Object.entries(values).map(([field, value]) => (
              <CodeBlock key={field} title={field} text={value} />
            ))}
          </div>
        </details>
      ))}
    </section>
  )
}
