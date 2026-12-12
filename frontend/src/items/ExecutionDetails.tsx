import type { Item } from '@/ingest/display'
import { inputConflictSignal } from '@/ingest/inputReview'
import { itemLink } from '@/layout/navigation'
import type { InputGroup } from './inputs'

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

export function InputWarning({ item, review }: { item: Item; review: Item[] }) {
  return (
    <section
      aria-label={inputConflictSignal}
      className="mt-3 space-y-1 rounded-md border p-3 text-[13px]"
    >
      <p className="font-medium text-warning">Different inputs share this ID.</p>
      <p>Check the Input and Input ID mappings. These runs stay outside input groups.</p>
      {review
        .filter((other) => other.trace.id !== item.trace.id)
        .map((other) => (
          <a
            key={other.trace.id}
            className="block text-link underline"
            href={itemLink(other.trace.id)}
          >
            Compare with {other.trace.id}
          </a>
        ))}
    </section>
  )
}

export function ExecutionDetails({
  item,
  group,
  review,
}: {
  item: Item
  group?: InputGroup
  review?: Item[]
}) {
  return (
    <div className="border-b pb-4">
      <h2>Execution details</h2>
      {review && <InputWarning item={item} review={review} />}
      <dl className="mt-3 space-y-2 text-[13px]">
        {Object.entries({
          'Input ID': item.trace.inputId,
          'Shared input':
            group && group.sources.size > 1
              ? group.runs + ' runs across ' + group.sources.size + ' sources'
              : undefined,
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
