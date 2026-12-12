import type { Item } from '@/ingest/display'
import { CodeBlock } from '@/trace/ToolDetails'

export function ExecutionDetails({ item }: { item: Item }) {
  const { trace } = item
  return (
    <>
      <div className="border-b pb-4">
        <h2>Execution details</h2>
        <dl className="mt-3 space-y-2 text-[13px]">
          {Object.entries({
            'Input ID': trace.inputId,
            Source: item.source,
            Batch: item.batches.join(', '),
            Metadata: item.metadata,
            Mapping: item.projection && item.projection.batch + ' · v' + item.projection.version,
            'Producer ID': item.projection?.producerId,
          }).map(
            ([name, value]) =>
              value && (
                <div key={name} className="grid grid-cols-[76px_1fr] gap-1">
                  <dt className="text-secondary">{name}</dt>
                  <dd className="font-mono text-xs leading-5">{value}</dd>
                </div>
              ),
          )}
        </dl>
      </div>
      {item.revisions && (
        <section className="space-y-3 rounded-md border p-3 text-[13px]">
          <h3 className="text-warning">Mapping changes · unresolved</h3>
          <p>This view uses the latest mapping. Earlier values remain available for comparison.</p>
          {item.revisions.map(({ batch, version, values }) => (
            <details key={batch + version} className="border-t pt-2">
              <summary className="cursor-pointer rounded-sm font-medium">
                Previous values · {batch} · v{version}
              </summary>
              <div className="mt-2 space-y-3">
                {Object.entries(values).map(([field, value]) => (
                  <CodeBlock key={field} title={field} text={value} />
                ))}
              </div>
            </details>
          ))}
        </section>
      )}
    </>
  )
}
