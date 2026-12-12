import type { Item } from '@/ingest/display'

function sampling(item: Item) {
  return item.batches
    .map((batch) => {
      const roles = item.roles[batch]?.map((role) =>
        role === 'challenge' ? 'Challenge' : 'Development',
      )
      return batch + ' · ' + roles?.sort().join(', ')
    })
    .join('\n')
}

export function ExecutionDetails({ item }: { item: Item }) {
  return (
    <div className="border-b pb-4">
      <h2>Execution details</h2>
      <dl className="mt-3 space-y-2 text-[13px]">
        {Object.entries({
          'Input ID': item.trace.inputId,
          Source: item.source,
          'Batch · role': sampling(item),
          Metadata: item.metadata,
          Mapping: item.projection && item.projection.batch + ' · v' + item.projection.version,
          'Producer ID': item.projection?.producerId,
        }).map(
          ([name, value]) =>
            value && (
              <div key={name} className="grid grid-cols-[76px_1fr] gap-1">
                <dt className="text-secondary">{name}</dt>
                <dd className="whitespace-pre-line font-mono text-xs leading-5">{value}</dd>
              </div>
            ),
        )}
      </dl>
    </div>
  )
}
